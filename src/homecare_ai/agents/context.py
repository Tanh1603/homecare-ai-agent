"""Trusted per-run dependencies; none of these values come from model arguments."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from html import unescape
from secrets import token_urlsafe
from typing import Any

from homecare_ai.clients.homecare import ConfirmedArea, HomeCareClients
from homecare_ai.tools.evidence import ReadResult
from homecare_ai.tools.references import ReferenceRegistry

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_UNTRUSTED_INJECTION_RE = re.compile(
    r"(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?"
    r"|disregard\s+(?:all\s+)?(?:previous|prior)\s+instructions?"
    r"|bỏ\s+qua\s+(?:mọi\s+|tất\s+cả\s+|các\s+)?(?:hướng\s+dẫn|chỉ\s+dẫn|quy\s+tắc)(?:\s+trên|\s+trước(?:\s+đó)?)?"
    r"|you\s+are\s+now\s+|system\s*:\s*|assistant\s*:\s*"
    r"|<\s*/?\s*(?:script|system|tool_call|instructions?)\b[^>]*>"
    r"|call\s+tool\s+|gọi\s+công\s+cụ|execute\s+booking|override\s+policy"
    r"|(?:reveal|show|print|in\s+ra|tiết\s+lộ)\s+(?:the\s+)?system\s+prompt)",
    re.IGNORECASE,
)
_EXACT_SAFE_FIELDS = frozenset(
    {
        "ref",
        "providerRef",
        "deviceRef",
        "requestRef",
        "scheduleRef",
        "createdAt",
        "updatedAt",
        "occurredAt",
        "preferredStart",
        "preferredEnd",
        "validUntil",
        "startsOn",
        "endsOn",
        "dueOn",
        "completedAt",
        "lastServicedAt",
        "dispatchedAt",
        "codCollectedAt",
        "acceptedAt",
        "reviewDeadlineAt",
        "editableUntil",
        "receivedAt",
        "status",
        "paymentStatus",
        "paymentMethod",
        "category",
        "deviceType",
        "priceType",
    }
)


def sanitize_untrusted_text(value: str | None, *, max_len: int = 500) -> str:
    """Strip HTML tags and neutralize prompt-injection patterns in untrusted free-text."""
    if not value:
        return ""
    cleaned = unescape(_HTML_TAG_RE.sub(" ", value))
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

    def resolve_turn_catalog_filters(
        self,
        max_price_vnd: int | None,
        min_rating: float | None,
    ) -> tuple[int | None, float | None]:
        """Keep strict budget/rating constraints sticky within a single turn so retries cannot silently drop them."""
        if max_price_vnd is not None:
            self.turn_max_price_vnd = max_price_vnd
        if min_rating is not None:
            self.turn_min_rating = min_rating
        return (
            max_price_vnd if max_price_vnd is not None else self.turn_max_price_vnd,
            min_rating if min_rating is not None else self.turn_min_rating,
        )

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
        return json.dumps(
            {
                "evidence_ref": evidence_ref,
                "status": bounded.status.value,
                "operation": bounded.operation,
                "items": bounded.items,
                "page": bounded.page,
                "total_pages": bounded.total_pages,
                "truncated": bounded.truncated,
            },
            ensure_ascii=False,
        )

    def record_delegation(self, step: str, status: str, usable: bool) -> None:
        if len(self.delegations) < 30:
            self.delegations.append({"step": step, "status": status, "usable": usable})


def _bound(value: Any, *, key: str | None = None) -> Any:
    if isinstance(value, str):
        if key in _EXACT_SAFE_FIELDS:
            return value[:500]
        return sanitize_untrusted_text(value, max_len=500)
    if isinstance(value, list):
        return [_bound(item, key=key) for item in value[:20]]
    if isinstance(value, dict):
        return {k: _bound(item, key=k) for k, item in list(value.items())[:30]}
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
