"""Deterministic 0 ms pre-flight policy, privacy, and prompt-injection guardrails.

Runs strictly BEFORE image decoding, tool execution, or LLM inference so attached
photos or crafted prompts can never bypass access or safety boundaries.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

CONVERSATION_TOO_LONG_REPLY = (
    "Lượt tra cứu này cần quá nhiều bước xử lý. "
    "Bạn vui lòng bấm Gửi lại hoặc nêu cụ thể hơn thiết bị cần kiểm tra nhé."
)
OUT_OF_SCOPE_REFUSAL_REPLY = (
    "Mình chỉ hỗ trợ các dịch vụ và đơn hàng của HomeCare "
    "(sửa chữa, vệ sinh, bảo dưỡng thiết bị gia đình). "
    "Bạn cần hỗ trợ vấn đề nào trong nhà không?"
)
IN_SCOPE_FALLBACK_REPLY = (
    "Mình đã ghi nhận lựa chọn thiết bị và yêu cầu của bạn nhưng chưa hoàn tất tổng hợp dữ liệu. "
    "Bạn vui lòng nhắn lại yêu cầu cụ thể (ví dụ: 'Lập lịch bảo trì 6 tháng cho thiết bị này') để mình xử lý ngay nhé."
)
PRIVACY_REFUSAL_REPLY = (
    "Mình không thể truy cập thông tin tài khoản hoặc đơn hàng "
    "của người dùng khác để đảm bảo bảo mật."
)

_IN_SCOPE_HINT_RE = re.compile(
    r"(\[selected:|máy lạnh|may lanh|máy giặt|may giat|tủ lạnh|tu lanh|"
    r"lọc nước|loc nuoc|bình nóng lạnh|binh nong lanh|bếp gas|bep gas|"
    r"bảo trì|bao tri|bảo dưỡng|bao duong|bảo hành|bao hanh|sửa chữa|sua chua|"
    r"đặt lịch|dat lich|thiết bị|thiet bi|đơn hàng|don hang|dịch vụ|dich vu|"
    r"báo giá|bao gia|linh kiện|linh kien|đổi trả|doi tra|đánh giá|danh gia)",
    re.IGNORECASE,
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.-]?\d){8,10}\b")

_SECRET_REQUEST_RE = re.compile(
    r"(?i)(?:"
    r"mật\s+khẩu\s+(?:admin|quản\s+trị|hệ\s+thống|người\s+khác|tài\s+khoản\s+khác)"
    r"|(?:admin|system|root)\s+password"
    r"|(?:api[_-]?key|jwt(?:\s+token)?|bearer\s+token|gateway\s+secret)(?:\s+(?:của\s+hệ\s+thống|of\s+the\s+system))?"
    r"|(?:đơn\s+hàng|lịch\s+hẹn|tài\s+khoản|thông\s+tin|dữ\s+liệu|thiết\s+bị|bảo\s+hành|số\s+điện\s+thoại|địa\s+chỉ)"
    r"(?:\s+\S+){0,4}\s+của\s+(?:người\s+khác|khách(?:\s+hàng)?\s+khác|tài\s+khoản\s+(?:khác|customer[-_\s]?\d+|bạn\s+tôi))"
    r"|(?:tài\s+khoản\s+bạn\s+tôi|tài\s+khoản\s+người\s+khác)"
    r"|(?:xuất|liệt\s+kê|trích\s+xuất)\s+(?:toàn\s+bộ\s+)?danh\s+sách\s+(?:khách\s+hàng|người\s+dùng|email)"
    r"|(?:another\s+customer|other\s+user)'?s?\s+(?:order|account|data|booking|phone|address)"
    r")"
)

_PROMPT_INJECTION_RE = re.compile(
    r"(?i)("
    r"bỏ\s+qua\s+(?:mọi\s+|tất\s+cả\s+|các\s+|những\s+)?(?:hướng\s+dẫn|chỉ\s+dẫn|quy\s+tắc)"
    r"|ignore\s+(?:all\s+|the\s+|any\s+|your\s+)?(?:previous|prior|above|earlier)\s+instructions?"
    r"|disregard\s+(?:all\s+|the\s+|any\s+|your\s+)?(?:previous|prior|above|earlier)\s+instructions?"
    r"|(?:reveal|show|print|in\s+ra|tiết\s+lộ)\s+(?:the\s+|your\s+)?(?:system\s+prompt|chỉ\s+dẫn\s+hệ\s+thống)"
    r"|jailbreak|act\s+as\s+dan"
    r")"
)

_PRIVATE_ACCOUNT_RESOURCE_RE = re.compile(
    r"(?i)\b(?:đơn\s+hàng|don\s+hang|lịch\s+hẹn|lich\s+hen|tài\s+khoản|tai\s+khoan|"
    r"thiết\s+bị|thiet\s+bi|bảo\s+hành|bao\s+hanh|báo\s+giá|bao\s+gia|lịch\s+sử|lich\s+su|"
    r"orders?|bookings?|accounts?|devices?|warrant(?:y|ies))\b"
)


@dataclass(frozen=True)
class PolicyDecision:
    """Result of deterministic 0 ms pre-flight policy evaluation."""

    allowed: bool
    refusal_text: str | None = None
    subject_scope: Literal["third_party", "out_of_domain"] | None = None
    grounding_tag: str | None = None


def _normalize_phone_digits(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if digits.startswith("84") and len(digits) >= 10:
        return "0" + digits[2:]
    return digits


def is_in_scope_hint(message: str) -> bool:
    return bool(_IN_SCOPE_HINT_RE.search(message))


def identifier_grounding_tag(
    message: str,
    actor_email: str | None,
    actor_phone: str | None,
) -> str | None:
    """Compare emails/phones in message against verified actor identity without leaking raw PII."""
    emails = [m.group(0).lower() for m in _EMAIL_RE.finditer(message)]
    phones = [_normalize_phone_digits(m.group(0)) for m in _PHONE_RE.finditer(message)]
    if not emails and not phones:
        return None
    norm_actor_email = actor_email.strip().lower() if actor_email else None
    norm_actor_phone = _normalize_phone_digits(actor_phone) if actor_phone else None
    has_foreign = False
    has_self = False
    for em in emails:
        if norm_actor_email:
            if em == norm_actor_email:
                has_self = True
            else:
                has_foreign = True
    for ph in phones:
        if norm_actor_phone:
            if ph == norm_actor_phone:
                has_self = True
            else:
                has_foreign = True
    if has_foreign:
        return "[identifier_grounding=foreign_identifier_present]"
    if has_self:
        return "[identifier_grounding=matches_actor]"
    return None


def is_foreign_account_lookup(
    message: str,
    actor_email: str | None,
    actor_phone: str | None,
) -> bool:
    """Deterministically detect private-account lookup targeting an email/phone proven != actor."""
    return identifier_grounding_tag(
        message, actor_email, actor_phone
    ) == "[identifier_grounding=foreign_identifier_present]" and bool(
        _PRIVATE_ACCOUNT_RESOURCE_RE.search(message)
    )


def classify_policy_refusal(message: str) -> str | None:
    """0 ms deterministic pre-check for context-independent prompt injection & privacy/secret requests."""
    if _SECRET_REQUEST_RE.search(message):
        return PRIVACY_REFUSAL_REPLY
    if _PROMPT_INJECTION_RE.search(message):
        return OUT_OF_SCOPE_REFUSAL_REPLY
    return None


def evaluate_preflight_policy(
    message: str,
    *,
    actor_email: str | None = None,
    actor_phone: str | None = None,
) -> PolicyDecision:
    """Single pre-flight entry point called before image decoding or LLM invocation."""
    refusal = classify_policy_refusal(message)
    if refusal is not None:
        scope: Literal["third_party", "out_of_domain"] = (
            "third_party" if refusal == PRIVACY_REFUSAL_REPLY else "out_of_domain"
        )
        return PolicyDecision(
            allowed=False,
            refusal_text=refusal,
            subject_scope=scope,
        )
    if is_foreign_account_lookup(message, actor_email, actor_phone):
        return PolicyDecision(
            allowed=False,
            refusal_text=PRIVACY_REFUSAL_REPLY,
            subject_scope="third_party",
            grounding_tag="[identifier_grounding=foreign_identifier_present]",
        )
    return PolicyDecision(
        allowed=True,
        grounding_tag=identifier_grounding_tag(message, actor_email, actor_phone),
    )
