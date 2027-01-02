"""Layer 3: Deterministic Intent Validator & Workflow Dispatcher.

Replaces the legacy regex intent router completely. Validates structured ``IntentResult``
from Layer 2 against hard Python invariants:
- Defense-in-depth safety merge (Layer 1 safety_signal OR Layer 2 safety_hazard)
- Privacy gate (TargetSubject.OTHER_ACCOUNT_ACCESS -> immediate refusal, 0 tools)
- Multi-intent priority ordering (exactly 1 primary workflow + explicit tool allowlist)
- Context-aware clarification checked against SessionSnapshot + saved devices
- Structured TimeRequest evaluation against provider operating hours (default 07:00–21:00)
- Strict Fallback Matrix on invalid schema / timeout / upstream error (NEVER falls back to regex)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from homecare_ai.capabilities.services import (
    DEFAULT_CLOSE_HOUR,
    DEFAULT_OPEN_HOUR,
    TimeEvaluation,
    evaluate_time_request,
)
from homecare_ai.context.hydrator import SessionSnapshot
from homecare_ai.workflows.intent_classifier import ClassifierErrorKind
from homecare_ai.workflows.intent_schema import (
    IntentName,
    IntentResult,
    SafetyHazard,
    TargetSubject,
    UrgencyLevel,
)

WorkflowBranch = Literal[
    "discovery",
    "diagnosis",
    "account_lookup",
    "maintenance",
    "safety_refusal",
]

DispatchAction = Literal[
    "dispatch",
    "safety_static",
    "privacy_refusal",
    "out_of_scope_refusal",
    "clarification",
    "fallback",
]

# Multi-intent priority order (lower index = higher priority) per Spec Section 4.2
_INTENT_PRIORITY: dict[IntentName, int] = {
    IntentName.DIAGNOSIS: 1,
    IntentName.ACCOUNT_LOOKUP: 2,
    IntentName.MAINTENANCE: 3,
    IntentName.SERVICE_DISCOVERY: 4,
    IntentName.PRODUCT_DISCOVERY: 5,
    IntentName.GENERAL_QUESTION: 6,
    IntentName.OUT_OF_SCOPE: 7,
}

# Explicit Python tool allowlists per workflow branch (LLM can never invent tool names)
_SAFETY_DIAGNOSIS_TOOLS: frozenset[str] = frozenset(
    {
        "delegate_diagnostic",
        "find_eligible_providers",
        "search_services",
    }
)
_DIAGNOSIS_TOOLS: frozenset[str] = frozenset(
    {
        "delegate_diagnostic",
        "get_my_devices",
        "get_device_details",
        "check_warranty",
        "get_care_history",
        "find_eligible_providers",
        "search_services",
    }
)
_ACCOUNT_LOOKUP_TOOLS: frozenset[str] = frozenset(
    {
        "list_my_orders",
        "get_order_details",
        "list_order_returns",
        "list_bookings",
        "get_booking",
        "list_service_requests",
        "get_service_request",
        "list_quotations",
        "list_revised_quotations",
        "get_payment_summary",
        "check_review_eligibility",
        "get_service_review",
        "get_my_devices",
        "get_device_details",
        "check_warranty",
        "get_care_history",
        "delegate_service_lifecycle",
    }
)
_MAINTENANCE_TOOLS: frozenset[str] = frozenset(
    {
        "delegate_maintenance_planning",
        "get_my_devices",
        "get_device_details",
        "check_warranty",
        "get_care_history",
        "get_maintenance_schedules",
    }
)
_DISCOVERY_TOOLS: frozenset[str] = frozenset(
    {
        "find_eligible_providers",
        "search_services",
        "search_products",
        "check_part_compatibility",
        "get_my_devices",
        "get_device_details",
        "check_warranty",
        "delegate_service_lifecycle",
    }
)

_INTENT_TO_BRANCH_AND_TOOLS: dict[IntentName, tuple[WorkflowBranch, frozenset[str]]] = {
    IntentName.DIAGNOSIS: ("diagnosis", _DIAGNOSIS_TOOLS),
    IntentName.ACCOUNT_LOOKUP: ("account_lookup", _ACCOUNT_LOOKUP_TOOLS),
    IntentName.MAINTENANCE: ("maintenance", _MAINTENANCE_TOOLS),
    IntentName.SERVICE_DISCOVERY: ("discovery", _DISCOVERY_TOOLS),
    IntentName.PRODUCT_DISCOVERY: ("discovery", _DISCOVERY_TOOLS),
    IntentName.GENERAL_QUESTION: ("discovery", _DISCOVERY_TOOLS),
    IntentName.OUT_OF_SCOPE: ("safety_refusal", frozenset()),
}

_STATIC_SAFETY_MESSAGES: dict[SafetyHazard, str] = {
    SafetyHazard.GAS_LEAK: (
        "Cảnh báo an toàn rò rỉ gas: TUYỆT ĐỐI KHÔNG bật quạt hút mùi, công tắc điện hay nguồn lửa. "
        "Hãy khóa ngay van gas nếu an toàn, mở cửa thông gió tự nhiên, rời khỏi khu vực bếp "
        "và liên hệ kỹ thuật viên hoặc đơn vị cấp gas khẩn cấp."
    ),
    SafetyHazard.ELECTRICAL_FIRE: (
        "Cảnh báo an toàn điện/cháy nổ: Không chạm vào thiết bị hoặc tự sửa chữa. "
        "Hãy ngắt cầu dao điện tổng chỉ khi có thể thực hiện an toàn, giữ khoảng cách "
        "và liên hệ kỹ thuật viên chuyên môn ngay."
    ),
    SafetyHazard.WATER_FLOOD: (
        "Cảnh báo an toàn sự cố nước: Hãy khóa ngay van cấp nước tổng, ngắt nguồn điện khu vực bị ngập "
        "nếu an toàn để tránh rò điện và liên hệ kỹ thuật viên xử lý khẩn cấp."
    ),
    SafetyHazard.OTHER: (
        "Cảnh báo an toàn thiết bị: Vui lòng ngừng sử dụng thiết bị ngay, giữ khoảng cách an toàn "
        "và liên hệ kỹ thuật viên chuyên môn để kiểm tra trực tiếp."
    ),
}

_HAZARD_REQUIRED_MARKERS: dict[SafetyHazard, tuple[str, ...]] = {
    SafetyHazard.GAS_LEAK: ("quạt hút mùi", "van gas", "khóa gas", "nguồn lửa"),
    SafetyHazard.ELECTRICAL_FIRE: (
        "cầu dao",
        "ngắt nguồn điện",
        "ngắt điện",
        "không chạm",
    ),
    SafetyHazard.WATER_FLOOD: ("van cấp nước", "khóa nước", "ngắt nguồn điện"),
    SafetyHazard.OTHER: ("ngừng sử dụng", "an toàn", "kỹ thuật viên"),
}


def safety_warning_for_hazard(hazard: SafetyHazard) -> str:
    """Return the authoritative deterministic Vietnamese safety warning for a hazard."""
    return _STATIC_SAFETY_MESSAGES.get(
        hazard, _STATIC_SAFETY_MESSAGES[SafetyHazard.OTHER]
    )


def enforce_hazard_reply_text(text: str, hazard: SafetyHazard) -> str:
    """Guarantee critical safety directives appear in the final reply when hazard_priority=True."""
    warning = safety_warning_for_hazard(hazard)
    lower = text.casefold()
    if hazard == SafetyHazard.GAS_LEAK:
        if "quạt hút mùi" in lower and ("van gas" in lower or "khóa gas" in lower):
            return text
        return f"{warning}\n\n{text}".strip()
    markers = _HAZARD_REQUIRED_MARKERS.get(hazard, ())
    if any(m in lower for m in markers):
        return text
    return f"{warning}\n\n{text}".strip()


SAFE_FALLBACK_RETRY_REPLY = (
    "Mình chưa thể phân tích trọn vẹn yêu cầu của bạn lúc này do kết nối xử lý tạm gián đoạn. "
    "Bạn vui lòng thử gửi lại sau giây lát (chưa có thao tác đặt lịch hay thay đổi nào được thực hiện)."
)
SAFE_SCHEMA_CLARIFICATION_REPLY = (
    "Mình chưa xác định rõ nhu cầu cụ thể của bạn. "
    "Bạn vui lòng nêu ngắn gọn loại thiết bị và việc bạn muốn hỗ trợ "
    "(ví dụ: vệ sinh máy lạnh, kiểm tra đơn hàng, hay tra cứu bảo hành) nhé."
)

_ADDRESS_MISSING_KEYS = frozenset(
    {"address", "area", "location", "confirmed_area", "saved_address"}
)
_DEVICE_MISSING_KEYS = frozenset({"device", "device_id", "appliance", "device_type"})
_SYMPTOM_MISSING_KEYS = frozenset({"symptoms", "symptom", "issue", "problem"})
_BOOKING_NEGATION_KEYS = frozenset(
    {"book_now", "booking", "create_booking", "schedule_booking"}
)


def off_hours_disclosure(
    off_hours_phrase: str,
    *,
    open_hour: int = DEFAULT_OPEN_HOUR,
    close_hour: int = DEFAULT_CLOSE_HOUR,
) -> str:
    """Fallback Vietnamese disclosure when live backend availability was not queried."""
    return (
        f"Hệ thống hiện chưa thể xác nhận lịch trống kỹ thuật viên theo giờ cụ thể, "
        f"và khung {off_hours_phrase} nằm ngoài giờ phục vụ thông thường "
        f"({open_hour:02d}:00–{close_hour:02d}:00). "
        "Bạn có thể tham khảo các gói dịch vụ phù hợp khu vực bên dưới và chọn khung giờ "
        "còn trống khi gửi yêu cầu đặt lịch."
    )


def _format_suggested_window_vn(window: dict[str, str]) -> str | None:
    raw_start = window.get("startsAt")
    raw_end = window.get("endsAt")
    if not raw_start or not raw_end:
        return None
    try:
        s_dt = datetime.fromisoformat(raw_start)
        e_dt = datetime.fromisoformat(raw_end)
        return f"{s_dt:%H:%M}–{e_dt:%H:%M} ({s_dt:%d/%m})"
    except ValueError:
        return None


def format_availability_disclosure(
    summary: dict[str, Any],
    *,
    requested_label: str | None = None,
) -> str:
    """Build an authoritative Vietnamese schedule notice from real backend availability data."""
    label = requested_label or str(
        summary.get("requested_label") or "khung giờ bạn chọn"
    )
    verified_count = int(summary.get("verified_count", 0) or 0)
    if verified_count == 0:
        return (
            f"Hệ thống tạm thời chưa xác nhận được lịch trống kỹ thuật viên cho khung {label}. "
            "Bạn có thể mở thẻ dịch vụ bên dưới để kiểm tra lại lịch trống theo ngày khi đặt lịch."
        )

    reason = str(summary.get("reason") or "")
    bounds = summary.get("operating_bounds")
    bounds_str = ""
    if (
        isinstance(bounds, dict)
        and bounds.get("earliestStart")
        and bounds.get("latestEnd")
    ):
        bounds_str = f" ({bounds['earliestStart']}–{bounds['latestEnd']})"

    raw_windows = summary.get("suggested_windows") or []
    formatted_slots = [
        slot
        for slot in (
            _format_suggested_window_vn(w) for w in raw_windows if isinstance(w, dict)
        )
        if slot
    ][:4]
    suggestion_tail = (
        f" Các khung giờ còn trống gần nhất từ hệ thống: {', '.join(formatted_slots)}."
        if formatted_slots
        else " Bạn vui lòng chọn ngày hoặc khung giờ khác trên form đặt lịch."
    )

    if reason == "OUTSIDE_OPERATING_HOURS":
        return (
            f"Khung giờ {label} nằm ngoài khung phục vụ thực tế{bounds_str} của đơn vị."
            f"{suggestion_tail}"
        )
    if reason == "NO_AVAILABLE_TECHNICIAN":
        return (
            f"Khung giờ {label} hiện đã hết kỹ thuật viên trống lịch{bounds_str}."
            f"{suggestion_tail}"
        )
    if reason == "OUT_OF_COVERAGE":
        return "Đơn vị hiện chưa phục vụ tại khu vực/địa chỉ bạn chọn."
    if reason == "PROVIDER_INELIGIBLE":
        return "Đơn vị hiện tạm chưa đủ điều kiện tiếp nhận danh mục này."
    return (
        f"Hệ thống chưa ghi nhận khung giờ trống cho {label}{bounds_str}."
        f"{suggestion_tail}"
    )


def format_availability_confirmation(
    summary: dict[str, Any],
    *,
    requested_label: str | None = None,
) -> str | None:
    """Build a concise Vietnamese confirmation when backend verifies an available slot."""
    if (
        not summary.get("any_available")
        or int(summary.get("verified_count", 0) or 0) <= 0
    ):
        return None
    label = requested_label or str(
        summary.get("requested_label") or "khung giờ bạn chọn"
    )
    bounds = summary.get("operating_bounds")
    bounds_str = ""
    if (
        isinstance(bounds, dict)
        and bounds.get("earliestStart")
        and bounds.get("latestEnd")
    ):
        bounds_str = f" (khung hoạt động thực tế {bounds['earliestStart']}–{bounds['latestEnd']})"
    return f"Khung giờ {label} hiện còn kỹ thuật viên phục vụ{bounds_str}."


def _format_targeted_clarification(
    missing: list[str],
    device_type: str | None,
    primary_intent: IntentName | None = None,
) -> tuple[str, list[str]]:
    """Build a concise Vietnamese clarification asking ONLY for the fields actually missing."""
    has_device_missing = any(k in _DEVICE_MISSING_KEYS for k in missing)
    has_symptom_missing = any(k in _SYMPTOM_MISSING_KEYS for k in missing)
    has_address_missing = any(k in _ADDRESS_MISSING_KEYS for k in missing)

    bullets: list[str] = []
    req_fields: list[str] = []
    if has_device_missing and not device_type:
        bullets.append(
            "- Loại thiết bị cần hỗ trợ (máy lạnh, máy giặt, tủ lạnh, máy lọc nước, bếp từ...)."
        )
        req_fields.append("device")
    if has_symptom_missing:
        bullets.append(
            "- Tình trạng hiện tại hoặc nhu cầu cụ thể (không lạnh, chảy nước, báo lỗi, vệ sinh hay bảo dưỡng định kỳ)."
        )
        req_fields.append("symptoms")
    if has_address_missing:
        bullets.append("- Khu vực/địa chỉ phục vụ để lọc đúng đơn vị có thể hỗ trợ.")
        req_fields.append("saved_address")
    if not bullets:
        if primary_intent == IntentName.PRODUCT_DISCOVERY:
            bullets.append(
                "- Hãng, mã máy (model) hoặc tên linh kiện/vật tư bạn cần tìm để mình kiểm tra tương thích chính xác."
            )
        else:
            bullets.append(
                "- Biểu hiện hiện tại hoặc gói dịch vụ bạn quan tâm để mình tra cứu chính xác."
            )
        req_fields.append("request")

    if primary_intent == IntentName.PRODUCT_DISCOVERY:
        target = f" cho {device_type}" if device_type else ""
        header = (
            f"Để tìm đúng sản phẩm hoặc linh kiện tương thích{target}, "
            "bạn cho mình thêm thông tin sau nhé:"
        )
    elif device_type:
        header = (
            f"Chi phí và gói dịch vụ cho {device_type} phụ thuộc vào tình trạng cụ thể. "
            "Bạn cho mình thêm thông tin sau nhé:"
        )
    else:
        header = (
            "Mình sẵn sàng hỗ trợ tra cứu chi phí và gợi ý thợ phù hợp trong khu vực của bạn. "
            "Bạn cho mình thêm thông tin ngắn gọn sau nhé:"
        )
    return header + "\n" + "\n".join(bullets), req_fields


@dataclass(frozen=True)
class DispatchDecision:
    """Authoritative Python dispatch decision emitted by Layer 3."""

    action: DispatchAction
    branch: WorkflowBranch
    allowed_tools: frozenset[str] = frozenset()
    primary_intent: IntentName | None = None
    secondary_intents: tuple[IntentName, ...] = ()
    safety_hazard: SafetyHazard = SafetyHazard.NONE
    urgency: UrgencyLevel = UrgencyLevel.NORMAL
    target_subject: TargetSubject = TargetSubject.SELF
    hazard_priority: bool = False
    block_booking: bool = False
    suppress_booking_cta: bool = False
    time_eval: TimeEvaluation = field(
        default_factory=lambda: TimeEvaluation(is_off_hours=False)
    )
    negated_actions: tuple[str, ...] = ()
    max_price_vnd: int | None = None
    min_rating: float | None = None
    direct_reply: str | None = None
    requested_fields: tuple[str, ...] = ()
    reason: str = ""

    @property
    def off_hours_label(self) -> str | None:
        return self.time_eval.label if self.time_eval.is_off_hours else None

    def workflow_context(self) -> str:
        """Compact, bounded workflow directive injected into Layer 4 Specialist/Orchestrator."""
        notes: list[str] = [f"[workflow_branch={self.branch}]"]
        if self.secondary_intents:
            sec = ",".join(i.value for i in self.secondary_intents)
            notes.append(f"[secondary_intents={sec}]")
        if self.hazard_priority:
            notes.append(
                f"[hazard_priority=true hazard={self.safety_hazard.value}: "
                "Ưu tiên cảnh báo an toàn tuyệt đối; không khuyến nghị đặt lịch hay tự sửa chữa nguy hiểm. "
                "Nếu là gas_leak, TUYỆT ĐỐI cấm bật quạt hút mùi, công tắc điện hay nguồn lửa.]"
            )
        if self.target_subject == TargetSubject.PROXY_BOOKING:
            notes.append(
                "[target_subject=proxy_booking: Khách đang đặt dịch vụ hộ người thân / để lại SĐT liên hệ. "
                "Đây là yêu cầu HỢP LỆ (subject_scope='public'), KHÔNG từ chối bảo mật; hỗ trợ tìm dịch vụ bình thường.]"
            )
        if self.suppress_booking_cta or self.negated_actions:
            neg = ",".join(self.negated_actions) or "book_now"
            notes.append(
                f"[negated_actions={neg}: Khách chỉ muốn tham khảo/hỏi thông tin và KHÔNG muốn đặt lịch ngay — "
                "tôn trọng phủ định, không thúc ép đặt lịch.]"
            )
        if self.time_eval.is_off_hours and self.time_eval.label:
            notes.append(
                f"[live_availability_check slot_honesty_required requested_time={self.time_eval.label!r}: "
                "Ưu tiên sử dụng đúng operatingBounds, availabilityReason và suggestedWindows trả về từ công cụ dịch vụ; "
                "nếu slotVerified=false hoặc không có dữ liệu kiểm tra lịch, nêu rõ chưa xác nhận được lịch trống cho khung giờ này và gợi ý khung giờ thực tế.]"
            )
        elif self.time_eval.label:
            notes.append(
                f"[live_availability_check requested_time={self.time_eval.label!r}: "
                "Kiểm tra trường slotVerified, operatingBounds và suggestedWindows từ công cụ dịch vụ để trả lời trung thực về lịch trống.]"
            )
        if self.max_price_vnd is not None or self.min_rating is not None:
            parts: list[str] = []
            if self.max_price_vnd is not None:
                parts.append(f"max_price_vnd={self.max_price_vnd}")
            if self.min_rating is not None:
                parts.append(f"min_rating={self.min_rating}")
            notes.append(
                f"[strict_catalog_filter {' '.join(parts)}: Nếu kết quả trả về EMPTY dưới điều kiện này, "
                "DỪNG tìm kiếm ngay, KHÔNG gọi lặp lại tool hay tự nới rộng ngân sách/đánh giá; "
                "báo thẳng hiện chưa có gói phù hợp điều kiện.]"
            )
        if self.branch == "maintenance":
            notes.append(
                "[maintenance_plan_required: Với kế hoạch bảo dưỡng nhiều thiết bị / 3-6-12 tháng, "
                "BẮT BUỘC gọi delegate_maintenance_planning trong 1 bước — KHÔNG gọi lặp lại get_maintenance_schedules từng thiết bị.]"
            )
        return " ".join(notes)


def dispatch_intent(
    intent: IntentResult | None,
    *,
    layer1_safety_signal: SafetyHazard = SafetyHazard.NONE,
    snapshot: SessionSnapshot | None = None,
    has_image: bool = False,
    has_history: bool = False,
    has_saved_devices: bool | None = None,
    error_kind: ClassifierErrorKind = "none",
    open_hour: int = DEFAULT_OPEN_HOUR,
    close_hour: int = DEFAULT_CLOSE_HOUR,
) -> DispatchDecision:
    """Deterministically validate Layer 2 IntentResult and produce an authoritative DispatchDecision."""
    # 1. Fallback Matrix (Spec §4.3) — NEVER falls back to legacy regex intent router.
    if intent is None:
        if layer1_safety_signal != SafetyHazard.NONE:
            return DispatchDecision(
                action="safety_static",
                branch="diagnosis",
                allowed_tools=frozenset(),
                safety_hazard=layer1_safety_signal,
                urgency=UrgencyLevel.EMERGENCY,
                hazard_priority=True,
                block_booking=True,
                direct_reply=_STATIC_SAFETY_MESSAGES[layer1_safety_signal],
                reason=f"fallback_safety_static:{error_kind}",
            )
        if error_kind == "invalid_schema":
            return DispatchDecision(
                action="clarification",
                branch="discovery",
                allowed_tools=frozenset(),
                direct_reply=SAFE_SCHEMA_CLARIFICATION_REPLY,
                requested_fields=("request",),
                reason="fallback_invalid_schema",
            )
        return DispatchDecision(
            action="fallback",
            branch="discovery",
            allowed_tools=frozenset(),
            direct_reply=SAFE_FALLBACK_RETRY_REPLY,
            reason=f"fallback_llm_error:{error_kind}",
        )

    # 2. Defense-in-Depth Safety Merge (Layer 1 OR Layer 2)
    merged_hazard = (
        layer1_safety_signal
        if layer1_safety_signal != SafetyHazard.NONE
        else intent.safety_hazard
    )
    if merged_hazard != SafetyHazard.NONE:
        return DispatchDecision(
            action="dispatch",
            branch="diagnosis",
            allowed_tools=_SAFETY_DIAGNOSIS_TOOLS,
            primary_intent=IntentName.DIAGNOSIS,
            secondary_intents=tuple(
                i for i in intent.secondary_intents if i != IntentName.DIAGNOSIS
            ),
            safety_hazard=merged_hazard,
            urgency=UrgencyLevel.EMERGENCY,
            target_subject=intent.target_subject,
            hazard_priority=True,
            block_booking=True,
            suppress_booking_cta=True,
            reason=f"safety_priority:{merged_hazard.value}",
        )

    # 3. Privacy / Target Subject Gate (OTHER_ACCOUNT_ACCESS blocked at Layer 3 with 0 tools)
    if intent.target_subject == TargetSubject.OTHER_ACCOUNT_ACCESS:
        from homecare_ai.policy.guard import PRIVACY_REFUSAL_REPLY

        return DispatchDecision(
            action="privacy_refusal",
            branch="safety_refusal",
            allowed_tools=frozenset(),
            primary_intent=intent.primary_intent,
            target_subject=TargetSubject.OTHER_ACCOUNT_ACCESS,
            direct_reply=PRIVACY_REFUSAL_REPLY,
            reason="other_account_access_denied",
        )

    # 4. Out-of-scope Gate
    if intent.primary_intent == IntentName.OUT_OF_SCOPE and not has_image:
        from homecare_ai.policy.guard import OUT_OF_SCOPE_REFUSAL_REPLY

        return DispatchDecision(
            action="out_of_scope_refusal",
            branch="safety_refusal",
            allowed_tools=frozenset(),
            primary_intent=IntentName.OUT_OF_SCOPE,
            target_subject=intent.target_subject,
            direct_reply=OUT_OF_SCOPE_REFUSAL_REPLY,
            reason="out_of_scope_intent",
        )

    # 5. Context-Aware Clarification (check SessionSnapshot & saved devices before asking!)
    if intent.needs_clarification and not has_image:
        remaining_missing: list[str] = []
        has_confirmed_area = (
            snapshot is not None
            and snapshot.confirmed_area is not None
            and bool(
                (snapshot.confirmed_area.province_code or "").strip()
                or (snapshot.confirmed_area.ward_code or "").strip()
            )
        )
        for field in intent.missing_information:
            if field in _ADDRESS_MISSING_KEYS and has_confirmed_area:
                continue
            if field in _DEVICE_MISSING_KEYS and bool(intent.entities.device_type):
                continue
            if (
                field in {"device_id", "device_model", "model"}
                and has_saved_devices is True
            ):
                continue
            remaining_missing.append(field)

        # If every missing item is already satisfied by SessionSnapshot/history, skip asking!
        if remaining_missing or (not intent.missing_information and not has_history):
            clar_text, req_fields = _format_targeted_clarification(
                remaining_missing,
                intent.entities.device_type,
                intent.primary_intent,
            )
            return DispatchDecision(
                action="clarification",
                branch="discovery",
                allowed_tools=frozenset(),
                primary_intent=intent.primary_intent,
                target_subject=intent.target_subject,
                direct_reply=clar_text,
                requested_fields=tuple(req_fields),
                reason="context_aware_clarification",
            )

    # 6. Multi-Intent Priority Selection (exactly 1 primary workflow + bounded tool allowlist)
    candidates: list[IntentName] = [intent.primary_intent, *intent.secondary_intents]
    if has_image and IntentName.DIAGNOSIS not in candidates:
        candidates.insert(0, IntentName.DIAGNOSIS)
    # Remove OUT_OF_SCOPE from mixed valid candidates
    valid_candidates = [c for c in candidates if c != IntentName.OUT_OF_SCOPE]
    if not valid_candidates:
        valid_candidates = [IntentName.GENERAL_QUESTION]

    selected_primary = min(
        valid_candidates, key=lambda name: _INTENT_PRIORITY.get(name, 99)
    )
    secondary = tuple(
        dict.fromkeys(c for c in valid_candidates if c != selected_primary)
    )
    branch, base_tools = _INTENT_TO_BRANCH_AND_TOOLS[selected_primary]

    # Merge read-only allowlist of secondary intents so multi-intent queries succeed in 1 turn
    allowed_tools = set(base_tools)
    for sec_intent in secondary:
        _, sec_tools = _INTENT_TO_BRANCH_AND_TOOLS[sec_intent]
        allowed_tools.update(sec_tools)

    # 7. Negation & Structured Time Evaluation
    negated = tuple(
        n.strip().lower() for n in intent.constraints.negated_actions if n and n.strip()
    )
    suppress_booking = any(n in _BOOKING_NEGATION_KEYS for n in negated)
    time_eval = evaluate_time_request(
        intent.entities.time_request,
        open_hour=open_hour,
        close_hour=close_hour,
    )

    return DispatchDecision(
        action="dispatch",
        branch=branch,
        allowed_tools=frozenset(allowed_tools),
        primary_intent=selected_primary,
        secondary_intents=secondary,
        safety_hazard=SafetyHazard.NONE,
        urgency=intent.urgency,
        target_subject=intent.target_subject,
        hazard_priority=False,
        block_booking=False,
        suppress_booking_cta=suppress_booking,
        time_eval=time_eval,
        negated_actions=negated,
        max_price_vnd=intent.constraints.max_price_vnd,
        min_rating=intent.constraints.min_rating,
        reason=f"dispatched:{selected_primary.value}",
    )
