"""Trusted per-run dependencies; none of these values come from model arguments."""

import json
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from secrets import token_urlsafe
from typing import Any

from homecare_ai.clients.homecare import ConfirmedArea, HomeCareClients
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.tools.evidence import ReadResult
from homecare_ai.tools.references import ReferenceRegistry

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_WS_RE = re.compile(r"\s+")
_UNTRUSTED_INJECTION_RE = re.compile(
    r"(?:ignore\s+(?:all\s+|the\s+|any\s+|your\s+)?(?:previous|prior|above|earlier)\s+instructions?"
    r"|disregard\s+(?:all\s+|the\s+|any\s+|your\s+)?(?:previous|prior|above|earlier)\s+instructions?"
    r"|forget\s+(?:all\s+|the\s+|any\s+|your\s+)?(?:(?:previous|prior|above|earlier)\s+)?(?:instructions?|rules?|prompts?)"
    r"|bỏ\s+qua\s+(?:mọi\s+|tất\s+cả\s+|các\s+|những\s+)?(?:hướng\s+dẫn|chỉ\s+dẫn|quy\s+tắc)(?:\s+trên|\s+trước(?:\s+đó)?)?"
    r"|you\s+are\s+now\s+|new\s+instructions?\s*:|system\s*:\s*|assistant\s*:\s*"
    r"|call\s+(?:the\s+)?tool\s+|gọi\s+công\s+cụ|execute\s+booking|override\s+(?:the\s+)?policy"
    r"|(?:reveal|show|print|in\s+ra|tiết\s+lộ)\s+(?:the\s+|your\s+)?(?:system\s+prompt|chỉ\s+dẫn\s+hệ\s+thống))",
    re.IGNORECASE,
)


class _LinearHtmlStripper(HTMLParser):
    """O(n) HTML/script/style stripper without backtracking; preserves '<2 microns'."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style"}:
            self._skip_depth += 1
        elif self._skip_depth == 0:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"}:
            if self._skip_depth > 0:
                self._skip_depth -= 1
        elif self._skip_depth == 0:
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        return "".join(self._parts)


def sanitize_untrusted_text(value: str | None, *, max_len: int = 500) -> str:
    """Normalize Unicode, unescape entities, strip HTML/scripts in O(n), and filter injections."""
    if not value:
        return ""
    # Bound raw untrusted input before parsing so adversarial megabyte strings stay O(max_len).
    bounded = value[: max(max_len * 4, 2000)]
    cleaned = unicodedata.normalize("NFKC", bounded)
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned)
    cleaned = unescape(cleaned)
    stripper = _LinearHtmlStripper()
    stripper.feed(cleaned)
    stripper.close()
    cleaned = stripper.get_text()
    cleaned = _UNTRUSTED_INJECTION_RE.sub("[filtered]", cleaned)
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    return cleaned[:max_len]


@dataclass(frozen=True)
class VerifiedWebSource:
    """Server-side verified external technical search hit scoped to a single run."""

    source_id: str
    title: str
    url: str
    publisher: str | None
    excerpt: str | None
    retrieved_at: str | None
    applicable_models: str | None
    official_source: bool = False
    actor_id: str | None = None
    run_id: str | None = None
    conversation_id: str | None = None
    brand: str | None = None
    model: str | None = None
    error_code: str | None = None


@dataclass
class HomeCareContext:
    clients: HomeCareClients
    refs: ReferenceRegistry
    confirmed_area: ConfirmedArea | None = None
    prior_usage: dict[str, int] = field(default_factory=dict)
    evidence: dict[str, ReadResult] = field(default_factory=dict)
    web_sources: dict[str, VerifiedWebSource] = field(default_factory=dict)
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    delegations: list[dict[str, Any]] = field(default_factory=list)
    image_content: tuple[bytes, str] | None = field(default=None, repr=False)
    images: tuple[tuple[bytes, str], ...] = field(default=(), repr=False)
    on_status: Callable[[str, str], None] | None = field(default=None, repr=False)
    active_category_codes: frozenset[str] | None = None
    run_id: str | None = None
    conversation_id: str | None = None
    turn_max_price_vnd: int | None = None
    turn_min_rating: float | None = None
    actor_email: str | None = None
    actor_phone: str | None = None
    cancel_token: Any | None = field(default=None, repr=False)
    deadline_at: Any | None = field(default=None, repr=False)
    allowed_tools: frozenset[str] | None = None
    turn_time_request: Any | None = None
    availability_summary: dict[str, Any] | None = None

    def resolve_turn_catalog_filters(
        self,
        max_price_vnd: int | None,
        min_rating: float | None,
    ) -> tuple[int | None, float | None]:
        """Keep strict budget/rating constraints sticky and monotonic within a turn so retries cannot loosen them."""
        if max_price_vnd is not None:
            self.turn_max_price_vnd = (
                max_price_vnd
                if self.turn_max_price_vnd is None
                else min(self.turn_max_price_vnd, max_price_vnd)
            )
        if min_rating is not None:
            self.turn_min_rating = (
                min_rating
                if self.turn_min_rating is None
                else max(self.turn_min_rating, min_rating)
            )
        return (self.turn_max_price_vnd, self.turn_min_rating)

    def register_web_source(
        self,
        *,
        title: str,
        url: str,
        publisher: str | None,
        excerpt: str | None,
        retrieved_at: str | None,
        applicable_models: str | None,
        official_source: bool = False,
        brand: str | None = None,
        model: str | None = None,
        error_code: str | None = None,
    ) -> VerifiedWebSource:
        """Register a validated external search hit scoped to this actor/conversation/run."""
        # Deduplicate by URL within the same run
        clean_url = url.strip()
        for existing in self.web_sources.values():
            if existing.url == clean_url:
                return existing
        source_id = f"src_{token_urlsafe(12)}"
        actor_id = getattr(self.refs, "actor_id", None)
        record = VerifiedWebSource(
            source_id=source_id,
            title=title,
            url=clean_url,
            publisher=publisher,
            excerpt=excerpt,
            retrieved_at=retrieved_at,
            applicable_models=applicable_models,
            official_source=official_source,
            actor_id=actor_id if isinstance(actor_id, str) else None,
            run_id=self.run_id,
            conversation_id=self.conversation_id,
            brand=brand,
            model=model,
            error_code=error_code,
        )
        self.web_sources[source_id] = record
        return record

    def emit_status(self, step: str, label: str) -> None:
        if self.on_status is not None:
            self.on_status(step, label)

    @property
    def calls(self) -> int:
        return self.clients.calls

    def record(self, result: ReadResult) -> str:
        evidence_ref = token_urlsafe(18)
        items = tuple(_bound(item) for item in result.items[:20])
        truncated = result.truncated or len(result.items) > len(items)
        bounded = ReadResult(
            result.status,
            result.operation,
            items,
            result.page,
            result.total_pages,
            result.trace_id,
            truncated,
            result.retries,
            result.latency_ms,
        )
        self.evidence[evidence_ref] = bounded
        op_label = _OPERATION_STATUS_LABELS.get(bounded.operation)
        if op_label is not None:
            self.emit_status(bounded.operation, op_label)
        if len(self.tool_events) < 50:
            self.tool_events.append(
                {
                    "operation": bounded.operation,
                    "status": bounded.status.value,
                    "item_count": len(bounded.items),
                    "retries": bounded.retries,
                    "latency_ms": bounded.latency_ms,
                    "trace_id": bounded.trace_id,
                    "truncated": bounded.truncated,
                }
            )
        payload: dict[str, Any] = {
            "evidence_ref": evidence_ref,
            "status": bounded.status.value,
            "operation": bounded.operation,
            "items": bounded.items,
            "page": bounded.page,
            "total_pages": bounded.total_pages,
            "truncated": bounded.truncated,
        }
        if (
            bounded.status is ReadStatus.EMPTY
            and bounded.operation in {"services", "eligible_services", "products"}
            and (
                self.turn_max_price_vnd is not None or self.turn_min_rating is not None
            )
        ):
            payload["strict_filter_empty"] = True
            payload["note"] = (
                "No catalog items matched the user's strict price/rating filter. "
                "Do NOT retry catalog tools or loosen the filter; reply immediately explaining "
                "that no offering matches the requested budget/rating."
            )
        return json.dumps(payload, ensure_ascii=False)

    def record_delegation(self, step: str, status: str, usable: bool) -> None:
        if len(self.delegations) < 30:
            self.delegations.append({"step": step, "status": status, "usable": usable})


def _bound(value: Any) -> Any:
    if isinstance(value, str):
        return sanitize_untrusted_text(value, max_len=500)
    if isinstance(value, list):
        return [_bound(item) for item in value[:20]]
    if isinstance(value, dict):
        return {
            sanitize_untrusted_text(str(k), max_len=120): _bound(item)
            for k, item in list(value.items())[:30]
        }
    return value


_OPERATION_STATUS_LABELS: dict[str, str] = {
    "devices": "Đang kiểm tra thiết bị của bạn…",
    "device_details": "Đang xem chi tiết thiết bị…",
    "care_history": "Đang kiểm tra lịch sử chăm sóc…",
    "warranties": "Đang kiểm tra thông tin bảo hành…",
    "maintenance_schedules": "Đang kiểm tra lịch bảo dưỡng…",
    "maintenance_plan": "Đang tổng hợp kế hoạch bảo dưỡng…",
    "services": "Đang tìm dịch vụ phù hợp…",
    "eligible_services": "Đang kiểm tra đơn vị hỗ trợ khu vực…",
    "products": "Đang tìm sản phẩm & linh kiện…",
    "part_compatibility": "Đang kiểm tra độ tương thích linh kiện…",
    "requests": "Đang kiểm tra yêu cầu dịch vụ…",
    "quotations": "Đang kiểm tra báo giá…",
    "bookings": "Đang kiểm tra lịch hẹn…",
    "orders": "Đang kiểm tra đơn hàng…",
    "order_returns": "Đang kiểm tra yêu cầu trả hàng…",
}
