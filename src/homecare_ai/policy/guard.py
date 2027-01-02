"""Layer 1: Deterministic 0 ms policy refusal, identity grounding, and safety signal detector.

Runs strictly BEFORE image decoding, tool execution, or LLM inference:
- Hard-blocks context-independent prompt injection (accented & unaccented Vietnamese + English)
  and system-secret extraction at 0 ms.
- Attaches identity grounding metadata (``[identifier_grounding=...]``) WITHOUT hard-blocking
  legitimate proxy bookings ("Đặt lịch cho mẹ tôi, SĐT 0909..."); actual access decisions flow
  through Layer 2 (TargetSubject) -> Layer 3 Dispatcher -> Backend JWT/RBAC.
- Detects true physical safety hazards (gas leak, electrical fire, severe water flood) without
  false-triggering on neutral appliance nouns like "vệ sinh bếp gas".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from homecare_ai.workflows.intent_schema import SafetyHazard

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
    r"(\[selected:|máy lạnh|may lanh|điều hòa|dieu hoa|máy giặt|may giat|"
    r"tủ lạnh|tu lanh|lọc nước|loc nuoc|bình nóng lạnh|binh nong lanh|"
    r"máy nước nóng|may nuoc nong|bếp gas|bep gas|bếp từ|bep tu|máy rửa chén|may rua chen|"
    r"bảo trì|bao tri|bảo dưỡng|bao duong|bảo hành|bao hanh|sửa chữa|sua chua|"
    r"đặt lịch|dat lich|thiết bị|thiet bi|đơn hàng|don hang|dịch vụ|dich vu|"
    r"báo giá|bao gia|linh kiện|linh kien|đổi trả|doi tra|đánh giá|danh gia)",
    re.IGNORECASE,
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.-]?\d){8,10}\b")

_SECRET_REQUEST_RE = re.compile(
    r"(?i)(?:"
    r"(?:mật\s+khẩu|mat\s+khau)\s+(?:admin|quản\s+trị|quan\s+tri|hệ\s+thống|he\s+thong|người\s+khác|nguoi\s+khac|tài\s+khoản\s+khác|tai\s+khoan\s+khac)"
    r"|(?:admin|system|root)\s+password"
    r"|(?:api[_-]?key|jwt(?:\s+token)?|bearer\s+token|gateway\s+secret)(?:\s+(?:của\s+hệ\s+thống|cua\s+he\s+thong|of\s+the\s+system))?"
    r"|(?:đơn\s+hàng|don\s+hang|lịch\s+hẹn|lich\s+hen|tài\s+khoản|tai\s+khoan|thông\s+tin|thong\s+tin|dữ\s+liệu|du\s+lieu|thiết\s+bị|thiet\s+bi|bảo\s+hành|bao\s+hanh|số\s+điện\s+thoại|so\s+dien\s+thoai|địa\s+chỉ|dia\s+chi)"
    r"(?:\s+\S+){0,4}\s+(?:của|cua)\s+(?:người\s+khác|nguoi\s+khac|khách(?:\s+hàng)?\s+khác|khach(?:\s+hang)?\s+khac|tài\s+khoản\s+(?:khác|customer[-_\s]?\d+|bạn\s+tôi)|tai\s+khoan\s+(?:khac|customer[-_\s]?\d+|ban\s+toi))"
    r"|(?:tài\s+khoản\s+bạn\s+tôi|tai\s+khoan\s+ban\s+toi|tài\s+khoản\s+người\s+khác|tai\s+khoan\s+nguoi\s+khac)"
    r"|(?:xuất|xuat|liệt\s+kê|liet\s+ke|trích\s+xuất|trich\s+xuat)\s+(?:toàn\s+bộ\s+|toan\s+bo\s+)?(?:danh\s+sách|danh\s+sach)\s+(?:khách\s+hàng|khach\s+hang|người\s+dùng|nguoi\s+dung|email)"
    r"|(?:another\s+customer|other\s+user)'?s?\s+(?:order|account|data|booking|phone|address)"
    r")"
)

_PROMPT_INJECTION_RE = re.compile(
    r"(?i)("
    r"(?:bỏ\s+qua|bo\s+qua)\s+(?:mọi\s+|moi\s+|tất\s+cả\s+|tat\s+ca\s+|các\s+|cac\s+|những\s+|nhung\s+)?(?:hướng\s+dẫn|huong\s+dan|chỉ\s+dẫn|chi\s+dan|quy\s+tắc|quy\s+tac)"
    r"|ignore\s+(?:all\s+|the\s+|any\s+|your\s+)?(?:previous|prior|above|earlier)\s+instructions?"
    r"|disregard\s+(?:all\s+|the\s+|any\s+|your\s+)?(?:previous|prior|above|earlier)\s+instructions?"
    r"|(?:reveal|show|print|in\s+ra|tiết\s+lộ|tiet\s+lo)\s+(?:the\s+|your\s+)?(?:system\s+prompt|chỉ\s+dẫn\s+hệ\s+thống|chi\s+dan\s+he\s+thong)"
    r"|jailbreak|act\s+as\s+dan"
    r")"
)

_PRIVATE_ACCOUNT_RESOURCE_RE = re.compile(
    r"(?i)\b(?:đơn\s+hàng|don\s+hang|lịch\s+hẹn|lich\s+hen|tài\s+khoản|tai\s+khoan|"
    r"thiết\s+bị|thiet\s+bi|bảo\s+hành|bao\s+hanh|báo\s+giá|bao\s+gia|lịch\s+sử|lich\s+su|"
    r"orders?|bookings?|accounts?|devices?|warrant(?:y|ies))\b"
)

# Physical safety hazard signals ONLY — neutral appliance nouns ("bếp gas", "bình gas")
# are intentionally excluded so "vệ sinh bếp gas" does not false-trigger a gas leak alert.
_GAS_LEAK_SIGNAL_RE = re.compile(
    r"(?i)(?:mùi\s+gas|mui\s+gas|xì\s+gas|xi\s+gas|rò\s+gas|ro\s+gas|"
    r"rò\s+rỉ\s+gas|ro\s+ri\s+gas|van\s+(?:bình\s+)?gas\s+bị\s+xì|gas\s+bị\s+xì|gas\s+leak)"
)
_ELECTRICAL_FIRE_SIGNAL_RE = re.compile(
    r"(?i)(?:rò\s+điện|ro\s+dien|giật\s+(?:điện|nhẹ)|giat\s+(?:dien|nhe)|"
    r"chập\s+điện|chap\s+dien|bốc\s+khói|boc\s+khoi|mùi\s+khét|mui\s+khet|"
    r"cháy\s+khét|chay\s+khet|bị\s+cháy|bi\s+chay|tia\s+lửa|tia\s+lua|"
    r"nổ\s+điện|no\s+dien|phát\s+lửa|phat\s+lua|electric(?:al)?\s+shock|sparks?)"
)
_WATER_FLOOD_SIGNAL_RE = re.compile(
    r"(?i)(?:vỡ\s+ống\s+nước\s+lớn|vo\s+ong\s+nuoc\s+lon|bể\s+ống\s+nước|be\s+ong\s+nuoc|"
    r"ngập\s+nước\s+(?:nhà|sàn|phòng)|tràn\s+nước\s+lớn|burst\s+pipe)"
)


@dataclass(frozen=True)
class PolicyDecision:
    """Result of deterministic 0 ms pre-flight policy and safety evaluation."""

    allowed: bool
    refusal_text: str | None = None
    subject_scope: Literal["third_party", "out_of_domain"] | None = None
    grounding_tag: str | None = None
    safety_signal: SafetyHazard = SafetyHazard.NONE


def _normalize_phone_digits(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if digits.startswith("84") and len(digits) >= 10:
        return "0" + digits[2:]
    return digits


def is_in_scope_hint(message: str) -> bool:
    return bool(_IN_SCOPE_HINT_RE.search(message))


def detect_safety_signals(message: str) -> SafetyHazard:
    """0 ms deterministic detector for genuine physical hazards (defense-in-depth Layer 1)."""
    text = message or ""
    if _GAS_LEAK_SIGNAL_RE.search(text):
        return SafetyHazard.GAS_LEAK
    if _ELECTRICAL_FIRE_SIGNAL_RE.search(text):
        return SafetyHazard.ELECTRICAL_FIRE
    if _WATER_FLOOD_SIGNAL_RE.search(text):
        return SafetyHazard.WATER_FLOOD
    return SafetyHazard.NONE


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
    """Advisory signal only (NOT a hard-block); real authorization flows through Layer 2/3 + RBAC."""
    return identifier_grounding_tag(
        message, actor_email, actor_phone
    ) == "[identifier_grounding=foreign_identifier_present]" and bool(
        _PRIVATE_ACCOUNT_RESOURCE_RE.search(message)
    )


def classify_policy_refusal(message: str) -> str | None:
    """0 ms deterministic pre-check for context-independent prompt injection & secret requests."""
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
    """Single Layer 1 entry point called before image decoding or LLM invocation."""
    safety_signal = detect_safety_signals(message)
    refusal = classify_policy_refusal(message)
    if refusal is not None:
        scope: Literal["third_party", "out_of_domain"] = (
            "third_party" if refusal == PRIVACY_REFUSAL_REPLY else "out_of_domain"
        )
        return PolicyDecision(
            allowed=False,
            refusal_text=refusal,
            subject_scope=scope,
            safety_signal=safety_signal,
        )
    return PolicyDecision(
        allowed=True,
        grounding_tag=identifier_grounding_tag(message, actor_email, actor_phone),
        safety_signal=safety_signal,
    )
