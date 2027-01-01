import re
from collections.abc import Mapping
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from homecare_ai.agents.context import VerifiedWebSource
from homecare_ai.conversation.schemas import DiagnosticSource
from homecare_ai.tools.evidence import ReadResult
from homecare_ai.tools.references import ReferenceRegistry, ResourceType

FieldName = Literal[
    "device",
    "symptoms",
    "service",
    "provider",
    "saved_address",
    "preferred_window",
    "booking",
    "request",
]
ReplyKind = Literal[
    "answer",
    "clarification",
    "selection",
    "safety_escalation",
    "no_match",
    "abstention",
    "unavailable",
]
PresentationIntent = Literal[
    "summary",
    "comparison",
    "recommendation",
    "clarification",
    "status",
    "next_step",
]


class ProposedMaintenanceAction(BaseModel):
    """Typed in-chat action proposal; requires explicit user confirmation in Android."""

    model_config = ConfigDict(extra="forbid")
    action: Literal["set_maintenance_reminder", "create_maintenance_schedule"]
    schedule_ref: str | None = Field(default=None, max_length=128)
    device_ref: str | None = Field(default=None, max_length=128)
    device_label: str | None = Field(default=None, max_length=120)
    desired_enabled: bool | None = None
    title: str | None = Field(default=None, max_length=160)
    cadence_months: int | None = Field(default=None, ge=1, le=60)
    due_on: str | None = Field(default=None, max_length=16)
    reminder_lead_time_days: int | None = Field(default=None, ge=0, le=30)

    @field_validator("due_on")
    @classmethod
    def validate_due_on_iso(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        date.fromisoformat(cleaned)
        return cleaned


SafetyStatus = Literal["safe", "caution", "needs_professional_inspection", "hazard"]


class DiagnosticAssessment(BaseModel):
    """Structured multimodal/symptom assessment without invented confidence scores."""

    model_config = ConfigDict(extra="forbid")
    observations: list[str] = Field(default_factory=list, max_length=6)
    possible_causes: list[str] = Field(default_factory=list, max_length=6)
    uncertainty: Literal["low", "medium", "high"] = "medium"
    safety_status: SafetyStatus = "needs_professional_inspection"
    missing_information: list[str] = Field(default_factory=list, max_length=6)
    recommended_next_step: str | None = Field(default=None, max_length=300)
    source_ids: list[str] = Field(default_factory=list, max_length=5)
    sources: list[DiagnosticSource] = Field(default_factory=list, max_length=5)


SubjectScope = Literal["self", "third_party", "public", "out_of_domain"]

_LOOKUP_ONLY_OPERATIONS = frozenset(
    {
        "orders",
        "order_details",
        "order_returns",
        "bookings",
        "booking_details",
        "devices",
        "device_details",
        "warranties",
        "requests",
        "request_details",
        "quotations",
        "revised_quotations",
        "payment_summary",
        "services",
        "eligible_services",
        "products",
    }
)


class ReplyPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    internal_plan: str = Field(
        default="",
        max_length=600,
        description="Internal scratchpad only (never shown to the user).",
    )
    subject_scope: SubjectScope = Field(
        default="self",
        description=(
            "Request scope: 'self' (authenticated user's own account data), "
            "'public' (catalog/diagnostic/booking including contact phone), "
            "'third_party' (requesting another person/email/phone's private data), "
            "or 'out_of_domain' (unrelated to HomeCare)."
        ),
    )
    kind: ReplyKind
    evidence_refs: list[str] = Field(default_factory=list, max_length=4)
    requested_field: FieldName | None = None
    requested_fields: list[FieldName] = Field(default_factory=list, max_length=4)
    presentation_intent: PresentationIntent | None = None
    proposed_action: ProposedMaintenanceAction | None = None
    diagnostic_assessment: DiagnosticAssessment | None = None
    customer_note_vi: str | None = Field(
        default=None,
        max_length=700,
        description=(
            "Optional direct Vietnamese advice spoken to the customer (using 'mình'/'bạn'). "
            "Leave null for pure lookup lists where structured evidence already answers the question."
        ),
    )
    context_summary: str | None = Field(default=None, max_length=240)


class Reply(BaseModel):
    kind: str
    text: str
    evidence_refs: list[str] = Field(default_factory=list)
    requested_field: FieldName | None = None
    requested_fields: list[FieldName] = Field(default_factory=list)
    presentation_intent: PresentationIntent | None = None


class WorkerResult(BaseModel):
    """Typed non-authoritative evidence summary returned by read-only specialist agents."""

    model_config = ConfigDict(extra="forbid")
    status: Literal[
        "ok",
        "empty",
        "need_input",
        "safety_escalation",
        "inaccessible",
        "unavailable",
    ]
    summary_vi: str = Field(min_length=1, max_length=1500)
    evidence_refs: list[str] = Field(default_factory=list, max_length=4)
    source_ids: list[str] = Field(default_factory=list, max_length=5)
    unmet_fields: list[FieldName] = Field(default_factory=list, max_length=4)
    uncertainty: str | None = Field(default=None, max_length=300)
    recommended_next_step: str | None = Field(default=None, max_length=300)
    safety_status: SafetyStatus | None = None


QUESTIONS: dict[FieldName, str] = {
    "device": "Bạn đang muốn kiểm tra thiết bị nào?",
    "symptoms": "Thiết bị có triệu chứng gì, xuất hiện từ khi nào?",
    "service": "Bạn muốn sử dụng dịch vụ nào?",
    "provider": "Bạn muốn xem hoặc chọn đơn vị cung cấp nào?",
    "saved_address": "Bạn muốn kiểm tra tại địa chỉ đã lưu nào?",
    "preferred_window": "Bạn mong muốn khung thời gian phục vụ nào?",
    "booking": "Bạn muốn kiểm tra lịch hẹn nào?",
    "request": "Bạn muốn kiểm tra yêu cầu dịch vụ nào?",
}
LABELS = {
    "devices": "Thiết bị (thuộc tài khoản bạn đang đăng nhập)",
    "device_details": "Chi tiết thiết bị (thuộc tài khoản bạn đang đăng nhập)",
    "care_history": "Lịch sử chăm sóc (thuộc tài khoản bạn đang đăng nhập)",
    "warranties": "Hồ sơ bảo hành (thuộc tài khoản bạn đang đăng nhập)",
    "maintenance_schedules": "Lịch bảo dưỡng định kỳ (thuộc tài khoản bạn đang đăng nhập)",
    "maintenance_plan": "Kế hoạch bảo dưỡng (thuộc tài khoản bạn đang đăng nhập)",
    "services": "Dịch vụ",
    "eligible_services": "Dịch vụ phù hợp khu vực",
    "requests": "Yêu cầu dịch vụ (thuộc tài khoản bạn đang đăng nhập)",
    "request_details": "Chi tiết yêu cầu (thuộc tài khoản bạn đang đăng nhập)",
    "quotations": "Báo giá (thuộc tài khoản bạn đang đăng nhập)",
    "revised_quotations": "Báo giá điều chỉnh (thuộc tài khoản bạn đang đăng nhập)",
    "bookings": "Lịch hẹn (thuộc tài khoản bạn đang đăng nhập)",
    "booking_details": "Chi tiết lịch hẹn (thuộc tài khoản bạn đang đăng nhập)",
    "payment_summary": "Tóm tắt thanh toán (thuộc tài khoản bạn đang đăng nhập)",
    "review_eligibility": "Điều kiện đánh giá",
    "service_review": "Đánh giá dịch vụ",
    "products": "Sản phẩm & linh kiện",
    "part_compatibility": "Tương thích linh kiện",
    "orders": "Đơn hàng (thuộc tài khoản bạn đang đăng nhập)",
    "order_details": "Chi tiết đơn hàng (thuộc tài khoản bạn đang đăng nhập)",
    "order_returns": "Yêu cầu trả hàng & hoàn tiền (thuộc tài khoản bạn đang đăng nhập)",
}
FIELDS = {
    "name": "Tên",
    "category": "Danh mục",
    "deviceType": "Loại",
    "brand": "Hãng",
    "model": "Model",
    "status": "Trạng thái",
    "title": "Nội dung",
    "occurredAt": "Thời điểm",
    "kind": "Loại",
    "providerName": "Đơn vị",
    "serviceName": "Dịch vụ",
    "serviceCategory": "Danh mục",
    "requestType": "Loại yêu cầu",
    "issueDescription": "Mô tả sự cố",
    "preferredStart": "Thời gian mong muốn từ",
    "preferredEnd": "Thời gian mong muốn đến",
    "priceType": "Kiểu giá",
    "fixedPriceVnd": "Giá cố định",
    "agreedFixedPrice": "Giá cố định đã thống nhất",
    "inspectionFee": "Phí kiểm tra",
    "inspectionFeePolicy": "Chính sách phí kiểm tra",
    "inspectionFeeWarning": "Lưu ý phí kiểm tra",
    "durationMinutes": "Thời lượng (phút)",
    "providerRatingAvg": "Đánh giá đơn vị",
    "providerReviewCount": "Số lượt đánh giá đơn vị",
    "ratingAvg": "Đánh giá sản phẩm",
    "reviewCount": "Số lượt đánh giá",
    "basePrice": "Giá cơ bản",
    "priceVersion": "Phiên bản giá",
    "quoteKind": "Loại báo giá",
    "version": "Phiên bản",
    "currency": "Đơn vị tiền",
    "itemsTotal": "Tổng hạng mục",
    "inspectionFeePaid": "Phí kiểm tra đã thu",
    "inspectionFeeCredit": "Phí được khấu trừ",
    "totalDueAfterCredit": "Tổng còn phải trả",
    "validUntil": "Có hiệu lực đến",
    "purpose": "Mục đích",
    "expected": "Số tiền dự kiến",
    "collected": "Đã ghi nhận",
    "refunded": "Đã hoàn",
    "outstanding": "Còn lại",
    "recordedPayments": "Số khoản đã ghi nhận",
    "evidenceNote": "Ghi chú bằng chứng",
    "eligible": "Đủ điều kiện",
    "reasonCode": "Lý do",
    "acceptedAt": "Hoàn tất lúc",
    "reviewDeadlineAt": "Hạn đánh giá",
    "rating": "Điểm",
    "createdAt": "Ngày tạo",
    "updatedAt": "Cập nhật lúc",
    "editableUntil": "Có thể sửa đến",
    "completionSummary": "Tóm tắt hoàn tất",
    "technicianName": "Kỹ thuật viên",
    "extraCost": "Phí phát sinh",
    "extraCostStatus": "Trạng thái phí phát sinh",
    "workUpdates": "Tiến độ công việc",
    "existingReview": "Đánh giá hiện có",
    "quotedPrice": "Giá báo",
    "startsOn": "Bắt đầu",
    "endsOn": "Kết thúc",
    "warrantyCategory": "Loại bảo hành",
    "warrantyIssuer": "Bên phát hành",
    "verificationStatus": "Xác minh",
    "validityStatus": "Hiệu lực",
    "cadenceMonths": "Chu kỳ (tháng)",
    "dueOn": "Hạn bảo dưỡng",
    "reminderEnabled": "Nhắc lịch",
    "lastServicedAt": "Bảo dưỡng gần nhất",
    "completedAt": "Hoàn tất lúc",
    "sku": "Mã SKU",
    "productType": "Loại sản phẩm",
    "merchantName": "Đơn vị bán",
    "unitPrice": "Đơn giá",
    "availableQty": "Tồn kho khả dụng",
    "warrantyMonths": "Bảo hành (tháng)",
    "returnWindowDays": "Hạn đổi trả (ngày)",
    "installable": "Hỗ trợ lắp đặt",
    "compatibilityStatus": "Tương thích",
    "compatibilitySource": "Nguồn đối chiếu",
    "paymentMethod": "Phương thức thanh toán",
    "paymentStatus": "Trạng thái thanh toán",
    "totalAmount": "Tổng tiền",
    "dispatchedAt": "Thời điểm xuất hàng",
    "codCollectedAmount": "Tiền COD đã thu",
    "codCollectedAt": "Thời điểm thu COD",
    "deliveryFailureReason": "Lý do giao thất bại",
    "deliveryFailureCondition": "Tình trạng hàng hoàn",
    "orderLines": "Chi tiết sản phẩm",
    "productName": "Sản phẩm",
    "quantity": "Số lượng",
    "lineTotal": "Thành tiền",
    "fulfillmentStatus": "Trạng thái giao nhận",
    "deliveredQuantity": "Đã giao",
    "returnType": "Loại trả hàng",
    "reason": "Lý do",
    "receivedAt": "Thời điểm nhận hàng hoàn",
    "receivedCondition": "Tình trạng hàng nhận lại",
    "refundAmount": "Số tiền hoàn",
    "refundStatus": "Trạng thái hoàn tiền",
    "refundMethod": "Phương thức hoàn tiền",
    "refundReference": "Mã tham chiếu hoàn tiền",
}
ERRORS = {
    "EMPTY": "Trang này không có bản ghi.",
    "NEED_INPUT": "Cần bổ sung lựa chọn (ví dụ địa chỉ đã lưu) trước khi tra cứu.",
    "INVALID": "Tham số hoặc lựa chọn không hợp lệ.",
    "INACCESSIBLE": "Không thể truy cập dữ liệu này.",
    "REAUTH_REQUIRED": "Phiên hết hiệu lực hoặc không hợp lệ; cần đăng nhập lại.",
    "UNAVAILABLE": "Chưa thể xác minh dữ liệu từ HomeCare.",
}


_INTENT_LEAD_INS: dict[PresentationIntent, str] = {
    "summary": "Dưới đây là tóm tắt thông tin từ hệ thống HomeCare:",
    "comparison": "Dưới đây là thông tin so sánh các lựa chọn hiện có:",
    "recommendation": "Mình tìm thấy các lựa chọn phù hợp để bạn tham khảo:",
    "status": "Dưới đây là trạng thái cập nhật mới nhất:",
    "next_step": "Dưới đây là thông tin liên quan và bước tiếp theo bạn có thể thực hiện:",
}
_MONEY_FIELDS = {
    "fixedPriceVnd",
    "agreedFixedPrice",
    "inspectionFee",
    "basePrice",
    "itemsTotal",
    "inspectionFeePaid",
    "inspectionFeeCredit",
    "totalDueAfterCredit",
    "expected",
    "collected",
    "refunded",
    "outstanding",
    "extraCost",
    "quotedPrice",
    "unitPrice",
    "totalAmount",
    "codCollectedAmount",
    "lineTotal",
    "refundAmount",
}


def _format_vnd(amount: int) -> str:
    return f"{amount:,} đ".replace(",", ".")


def _format_service_row(row: dict[str, object]) -> str | None:
    name = _str_or_none(row.get("name"))
    if name is None:
        return None
    parts: list[str] = [name]
    provider = _str_or_none(row.get("providerName"))
    if provider:
        parts.append(f"Đơn vị: {provider}")
    price_type = _str_or_none(row.get("priceType"))
    fixed = _int_or_none(row.get("fixedPriceVnd"))
    base = _int_or_none(row.get("basePrice"))
    if price_type == "FIXED" and fixed is not None:
        parts.append(f"Giá cố định: {_format_vnd(fixed)}")
    elif base is not None:
        parts.append(f"Giá tham khảo từ {_format_vnd(base)}")
    fee = _int_or_none(row.get("inspectionFee"))
    fee_policy = _str_or_none(row.get("inspectionFeePolicy"))
    policy_upper = fee_policy.upper() if fee_policy else ""
    is_no_fee = policy_upper in {"NO_FEE", "FREE"}
    if is_no_fee:
        parts.append("Phí khảo sát: Miễn phí khảo sát")
    else:
        if fee is not None and fee > 0:
            parts.append(f"Phí kiểm tra: {_format_vnd(fee)}")
        if fee_policy:
            policy_labels = {
                "CREDIT_FULL": "Khấu trừ 100% vào tổng chi phí khi thi công",
                "DEDUCTED_FROM_TOTAL": "Khấu trừ 100% vào tổng chi phí khi thi công",
                "WAIVED_ON_PROCEED": "Miễn phí khảo sát khi đồng ý thi công",
                "NON_CREDITABLE": "Không khấu trừ vào chi phí thi công",
            }
            fee_policy_vi = policy_labels.get(policy_upper, fee_policy)
            parts.append(f"Chính sách phí kiểm tra: {fee_policy_vi}")
    fee_warning = _str_or_none(row.get("inspectionFeeWarning"))
    if fee_warning:
        parts.append(f"Lưu ý phí kiểm tra: {fee_warning}")
    duration = _int_or_none(row.get("durationMinutes"))
    if duration is not None:
        parts.append(f"Thời lượng: {duration} phút")
    rc = _int_or_none(row.get("providerReviewCount"))
    avg = _float_or_none(row.get("providerRatingAvg"))
    if rc and rc > 0 and avg is not None:
        parts.append(f"Đánh giá đơn vị: {avg:.1f}/5 ({rc} đánh giá)".replace(".", ","))
    return " — ".join(parts[:2]) + (
        " · " + " · ".join(parts[2:]) if len(parts) > 2 else ""
    )


def _format_product_row(row: dict[str, object]) -> str | None:
    name = _str_or_none(row.get("name"))
    if name is None:
        return None
    parts: list[str] = [name]
    merchant = _str_or_none(row.get("merchantName"))
    if merchant:
        parts.append(f"Cửa hàng: {merchant}")
    price = _int_or_none(row.get("unitPrice"))
    if price is not None:
        parts.append(f"Giá: {_format_vnd(price)}")
    qty = _int_or_none(row.get("availableQty"))
    if qty is not None:
        parts.append(f"Còn {qty} sản phẩm" if qty > 0 else "Hết hàng")
    rc = _int_or_none(row.get("reviewCount"))
    avg = _float_or_none(row.get("ratingAvg"))
    if rc and rc > 0 and avg is not None:
        parts.append(f"Đánh giá: {avg:.1f}/5 ({rc} đánh giá)".replace(".", ","))
    return " — ".join(parts[:2]) + (
        " · " + " · ".join(parts[2:]) if len(parts) > 2 else ""
    )


def _format_maintenance_plan_row(row: dict[str, object]) -> str | None:
    title = _str_or_none(row.get("title"))
    device_name = _str_or_none(row.get("device_name"))
    if not title and not device_name:
        return None
    priority_map = {"HIGH": "Ưu tiên cao", "MEDIUM": "Trung bình", "LOW": "Thấp"}
    priority = priority_map.get(str(row.get("priority") or "").upper())
    parts = [title or device_name or "Bảo dưỡng"]
    if device_name and device_name not in parts[0]:
        parts.append(device_name)
    if priority:
        parts.append(priority)
    due_on = _str_or_none(row.get("proposed_due_on"))
    if due_on:
        parts.append(f"Hạn: {due_on}")
    cadence = _int_or_none(row.get("cadence_months"))
    if cadence is not None:
        parts.append(f"Chu kỳ: {cadence} tháng")
    reason = _str_or_none(row.get("reason"))
    if reason:
        parts.append(reason)
    return " · ".join(parts)


def _format_natural_row(operation: str, row: dict[str, object]) -> str:
    if operation == "maintenance_plan":
        rendered = _format_maintenance_plan_row(row)
        if rendered:
            return rendered
    if operation in {"services", "eligible_services"}:
        rendered = _format_service_row(row)
        if rendered:
            return rendered
    if operation == "products":
        rendered = _format_product_row(row)
        if rendered:
            return rendered
    return _format_fields(row)


def _format_diagnostic_text(assessment: DiagnosticAssessment) -> str:
    """Render a grounded Vietnamese summary from a structured DiagnosticAssessment."""
    parts: list[str] = ["Đánh giá sơ bộ thiết bị"]
    obs = [o.strip() for o in assessment.observations if o.strip()]
    causes = [c.strip() for c in assessment.possible_causes if c.strip()]
    missing = [m.strip() for m in assessment.missing_information if m.strip()]
    if obs:
        parts.append("• Quan sát: " + "; ".join(obs))
    if causes:
        parts.append("• Nguyên nhân có thể: " + "; ".join(causes))
    if assessment.uncertainty:
        unc_map = {"low": "Thấp", "medium": "Trung bình", "high": "Cao"}
        parts.append(
            f"• Mức độ chưa chắc chắn: {unc_map.get(assessment.uncertainty, assessment.uncertainty)}"
        )
    if missing:
        parts.append("• Thông tin cần bổ sung: " + "; ".join(missing))
    next_step = _str_or_none(assessment.recommended_next_step)
    if next_step:
        parts.append(f"• Bước tiếp theo gợi ý: {next_step}")
    parts.append(
        "Đây là đánh giá sơ bộ, không thay thế kiểm tra trực tiếp của kỹ thuật viên."
    )
    return "\n".join(parts)


_SAFETY_ESCALATION_TEXT = (
    "Nếu có khói, mùi khét hoặc dấu hiệu điện nguy hiểm, hãy tránh tiếp xúc thiết bị "
    "và liên hệ kỹ thuật viên; ngắt nguồn chỉ khi có thể làm an toàn."
)
_UNVERIFIED_DIAGNOSTIC_CLAIM_RE = re.compile(
    r"(?:\b\d[\d.,]*\s*(?:k|nghìn|ngàn|triệu)?\s*(?:đ|₫|vnd|vnđ)\b"
    r"|chắc chắn được bảo hành|được chấp thuận bảo hành|miễn phí 100%"
    r"|còn lịch trống lúc|đang trống lịch|đã xác nhận đặt lịch)",
    re.IGNORECASE,
)


def _assert_no_unverified_business_claims(texts: list[str]) -> None:
    for item in texts:
        if _UNVERIFIED_DIAGNOSTIC_CLAIM_RE.search(item):
            raise ValueError(
                "Diagnostic assessment cannot assert unverified prices, warranty approvals, or slot availability"
            )


def _assert_diagnostic_no_unverified_business_claims(
    assessment: DiagnosticAssessment,
) -> None:
    texts = [
        *assessment.observations,
        *assessment.possible_causes,
        *assessment.missing_information,
        *(
            [assessment.recommended_next_step]
            if assessment.recommended_next_step
            else []
        ),
    ]
    _assert_no_unverified_business_claims(texts)


def _render_evidence_blocks(
    refs: list[str], evidence: dict[str, ReadResult]
) -> tuple[list[str], bool]:
    blocks: list[str] = []
    has_actionable_catalog = False
    for ref in refs:
        record = evidence[ref]
        lines = [LABELS[record.operation]]
        if record.status != "OK":
            lines.append(ERRORS[record.status])
        else:
            if (
                record.operation in {"services", "eligible_services", "products"}
                and record.items
            ):
                has_actionable_catalog = True
            for row in record.items:
                rendered = _format_natural_row(record.operation, row)
                if rendered:
                    lines.append(f"• {rendered}")
        if record.page is not None:
            lines.append(f"Trang {record.page}/{record.total_pages}.")
        if record.truncated:
            lines.append("Đã giới hạn phần hiển thị ở 20 mục đầu của trang.")
        if record.operation == "warranties":
            lines.append(
                "Hồ sơ bảo hành không đồng nghĩa yêu cầu bảo hành đã được chấp nhận."
            )
        blocks.append("\n".join(lines))
    return blocks, has_actionable_catalog


def render_reply(plan: ReplyPlan, evidence: dict[str, ReadResult]) -> Reply:
    # Control-flow enforcement: third-party privacy and out-of-domain scopes ALWAYS return
    # fixed templates with zero evidence/cards, never relying on LLM prose.
    if plan.subject_scope == "third_party":
        return Reply(
            kind="abstention",
            text=(
                "Mình không thể truy cập thông tin tài khoản hoặc đơn hàng "
                "của người dùng khác để đảm bảo bảo mật."
            ),
            presentation_intent=plan.presentation_intent,
        )
    if plan.subject_scope == "out_of_domain":
        return Reply(
            kind="abstention",
            text=(
                "Mình chỉ hỗ trợ các dịch vụ và đơn hàng của HomeCare "
                "(sửa chữa, vệ sinh, bảo dưỡng thiết bị gia đình). "
                "Bạn cần hỗ trợ vấn đề nào trong nhà không?"
            ),
            presentation_intent=plan.presentation_intent,
        )
    refs = plan.evidence_refs
    if len(set(refs)) != len(refs) or any(ref not in evidence for ref in refs):
        raise ValueError("Invalid evidence references")
    is_pure_lookup_list = (
        plan.kind == "answer"
        and bool(refs)
        and plan.diagnostic_assessment is None
        and plan.proposed_action is None
        and all(evidence[ref].operation in _LOOKUP_ONLY_OPERATIONS for ref in refs)
    )
    # Renderer-Owned Copy: pure lookup lists use deterministic Vietnamese lead-ins
    # rather than free-form LLM notes; advice/diagnostics/hazards render customer_note_vi verbatim.
    raw_note = plan.customer_note_vi.strip() if plan.customer_note_vi else ""
    clean_guidance = None if (not raw_note or is_pure_lookup_list) else raw_note
    has_verified_catalog_evidence = any(
        evidence[ref].status == "OK"
        and evidence[ref].operation in {"services", "eligible_services", "products"}
        and bool(evidence[ref].items)
        for ref in refs
    )
    if clean_guidance is not None and not has_verified_catalog_evidence:
        _assert_no_unverified_business_claims([clean_guidance])
    if plan.diagnostic_assessment is not None:
        _assert_diagnostic_no_unverified_business_claims(plan.diagnostic_assessment)

    # Deterministic safety policy: hazard ALWAYS enforces safety_escalation kind and
    # prepends the safety warning ONCE, while still allowing grounded guidance (e.g.,
    # cost factors, repair-vs-replace trade-offs) and verified survey/service evidence.
    is_hazard = plan.kind == "safety_escalation" or (
        plan.diagnostic_assessment is not None
        and plan.diagnostic_assessment.safety_status == "hazard"
    )
    if is_hazard:
        hazard_blocks: list[str] = [_SAFETY_ESCALATION_TEXT]
        if clean_guidance and _SAFETY_ESCALATION_TEXT not in clean_guidance:
            hazard_blocks.append(clean_guidance)
        valid_refs = [
            ref for ref in refs if evidence[ref].status == "OK" and evidence[ref].items
        ]
        if valid_refs:
            ev_blocks, has_catalog = _render_evidence_blocks(valid_refs, evidence)
            hazard_blocks.extend(ev_blocks)
            if has_catalog:
                hazard_blocks.append(
                    "Bạn có thể mở thẻ dịch vụ bên dưới để xem phí khảo sát hoặc đặt kỹ thuật viên kiểm tra."
                )
        return Reply(
            kind="safety_escalation",
            text="\n\n".join(hazard_blocks),
            evidence_refs=valid_refs,
            presentation_intent=plan.presentation_intent,
        )

    fields = list(dict.fromkeys(plan.requested_fields))
    if plan.requested_field is not None and plan.requested_field not in fields:
        fields.append(plan.requested_field)
    if plan.kind == "clarification":
        if not fields or refs:
            raise ValueError(
                "Clarification requires requested field(s) and no evidence"
            )
        return Reply(
            kind=plan.kind,
            text=" ".join(QUESTIONS[field] for field in fields),
            requested_field=fields[0],
            requested_fields=fields,
            presentation_intent=plan.presentation_intent or "clarification",
        )
    if fields:
        raise ValueError("Unexpected requested field")
    if plan.kind == "abstention":
        if refs:
            raise ValueError("Unexpected evidence")
        return Reply(
            kind=plan.kind,
            text=(
                "Mình chỉ hỗ trợ các dịch vụ và đơn hàng của HomeCare "
                "(sửa chữa, vệ sinh, bảo dưỡng thiết bị gia đình). "
                "Bạn cần hỗ trợ vấn đề nào trong nhà không?"
            ),
            presentation_intent=plan.presentation_intent,
        )
    if plan.kind == "unavailable":
        if refs:
            raise ValueError("Unexpected evidence")
        return Reply(
            kind=plan.kind,
            text="Mình chưa đủ thông tin đáng tin cậy để trả lời hoặc thực hiện yêu cầu này.",
            presentation_intent=plan.presentation_intent,
        )
    diag_block = (
        build_diagnostic_block(plan.diagnostic_assessment)
        if plan.diagnostic_assessment is not None
        else None
    )
    if not refs:
        if plan.kind == "answer" and (
            (plan.diagnostic_assessment is not None and diag_block is not None)
            or clean_guidance is not None
        ):
            parts: list[str] = []
            if plan.diagnostic_assessment is not None and diag_block is not None:
                parts.append(_format_diagnostic_text(plan.diagnostic_assessment))
            if clean_guidance is not None:
                parts.append(clean_guidance)
            return Reply(
                kind="answer",
                text="\n\n".join(parts),
                presentation_intent=plan.presentation_intent or "next_step",
            )
        raise ValueError(f"{plan.kind} requires evidence")
    statuses = [evidence[ref].status for ref in refs]
    if all(status == "INACCESSIBLE" for status in statuses):
        return Reply(
            kind="abstention",
            text=(
                "Mình không thể truy cập thông tin tài khoản hoặc đơn hàng "
                "của người dùng khác để đảm bảo bảo mật."
            ),
        )
    if all(status in {"UNAVAILABLE", "REAUTH_REQUIRED"} for status in statuses):
        return Reply(
            kind="unavailable",
            text="Mình chưa đủ thông tin đáng tin cậy để trả lời hoặc thực hiện yêu cầu này.",
        )
    if all(status == "NEED_INPUT" for status in statuses):
        return Reply(
            kind="clarification",
            text=QUESTIONS["saved_address"],
            requested_field="saved_address",
            requested_fields=["saved_address"],
            presentation_intent="clarification",
        )
    if all(status == "EMPTY" for status in statuses):
        return Reply(
            kind="no_match",
            text="Không tìm thấy bản ghi hoặc đơn vị phù hợp với yêu cầu hiện tại.",
            evidence_refs=refs,
            presentation_intent=plan.presentation_intent,
        )
    if plan.kind == "no_match":
        raise ValueError("no_match requires confirmed empty evidence")
    if (
        plan.kind == "answer"
        and plan.diagnostic_assessment is not None
        and diag_block is not None
        and all(status in {"INVALID", "INACCESSIBLE"} for status in statuses)
    ):
        return Reply(
            kind="answer",
            text=_format_diagnostic_text(plan.diagnostic_assessment),
            presentation_intent=plan.presentation_intent or "next_step",
        )
    effective_kind = plan.kind
    blocks: list[str] = []
    if plan.diagnostic_assessment is not None and diag_block is not None:
        blocks.append(_format_diagnostic_text(plan.diagnostic_assessment))
    if clean_guidance is not None:
        blocks.append(clean_guidance)
    elif plan.presentation_intent and plan.presentation_intent in _INTENT_LEAD_INS:
        blocks.append(_INTENT_LEAD_INS[plan.presentation_intent])
    ev_blocks, has_actionable_catalog = _render_evidence_blocks(refs, evidence)
    blocks.extend(ev_blocks)
    if has_actionable_catalog or plan.presentation_intent == "next_step":
        blocks.append(
            "Bạn có thể mở thẻ bên dưới để xem chi tiết hoặc tiếp tục thao tác trực tiếp trên ứng dụng."
        )
    if (
        plan.proposed_action is not None
        and plan.proposed_action.action == "set_maintenance_reminder"
        and plan.proposed_action.desired_enabled is not None
    ):
        matched_row = _find_schedule_row(
            plan.proposed_action.schedule_ref, refs, evidence
        )
        current_enabled = (
            matched_row.get("reminderEnabled")
            if isinstance(matched_row, dict)
            and isinstance(matched_row.get("reminderEnabled"), bool)
            else None
        )
        if (
            current_enabled is not None
            and current_enabled == plan.proposed_action.desired_enabled
        ):
            state_label = "đang được bật" if current_enabled else "đang được tắt"
            blocks.append(
                f"Nhắc nhở bảo dưỡng cho lịch này hiện {state_label}, nên không cần thay đổi thêm."
            )
    return Reply(
        kind=effective_kind,
        text="\n\n".join(blocks),
        evidence_refs=refs,
        presentation_intent=plan.presentation_intent,
    )


def _format_fields(row: dict[str, object]) -> str:
    parts: list[str] = []
    for k, v in row.items():
        if k not in FIELDS or v is None:
            continue
        formatted = _format_value(v, field_key=k)
        if formatted:
            parts.append(f"{FIELDS[k]}: {formatted}")
    return "; ".join(parts)


_VI_ENUM_LABELS: dict[str, str] = {
    "AIR_CONDITIONER": "Máy lạnh",
    "AC": "Máy lạnh",
    "WATER_PURIFIER": "Máy lọc nước",
    "WASHING_MACHINE": "Máy giặt",
    "FRIDGE": "Tủ lạnh",
    "REFRIGERATOR": "Tủ lạnh",
    "WATER_HEATER": "Máy nước nóng",
    "ACTIVE": "Đang hoạt động",
    "INACTIVE": "Ngừng hoạt động",
    "CONFIRMED": "Đã xác nhận",
    "PENDING": "Chờ xử lý",
    "REQUESTED": "Chờ tiếp nhận",
    "ACCEPTED": "Đã tiếp nhận",
    "ASSIGNED": "Đã điều phối",
    "IN_PROGRESS": "Đang thực hiện",
    "COMPLETED": "Hoàn thành",
    "CANCELLED": "Đã hủy",
    "DELIVERED": "Đã giao hàng",
    "FULFILLED": "Đã hoàn tất giao hàng",
    "PARTIALLY_FULFILLED": "Giao hàng một phần",
    "PENDING_PAYMENT": "Chờ thanh toán",
    "EXPIRED": "Đã hết hạn",
    "REFUNDED": "Đã hoàn tiền",
    "RETURN_REQUESTED": "Đang yêu cầu trả hàng",
    "APPROVED": "Đã duyệt",
    "REJECTED": "Đã từ chối",
    "PAID": "Đã thanh toán",
    "UNPAID": "Chưa thanh toán",
    "DIAGNOSTIC": "Khảo sát",
    "REPAIR": "Sửa chữa",
    "MAINTENANCE": "Bảo dưỡng",
    "INSTALLATION": "Lắp đặt",
    "EMERGENCY_HOME_REPAIR": "Sửa chữa khẩn cấp tại nhà",
    "NO_FEE": "Miễn phí khảo sát",
    "CREDIT_FULL": "Khấu trừ 100% khi thi công",
    "WAIVED_ON_PROCEED": "Miễn phí khi đồng ý thi công",
    "NON_CREDITABLE": "Không khấu trừ vào chi phí thi công",
    "PRODUCT_MANUFACTURER": "Bảo hành nhà sản xuất",
    "SERVICE_WARRANTY": "Bảo hành dịch vụ",
    "EXTENDED_WARRANTY": "Bảo hành mở rộng",
    "MANUFACTURER": "Nhà sản xuất",
    "PROVIDER": "Đơn vị dịch vụ",
    "MERCHANT": "Nhà bán hàng",
    "VERIFIED": "Đã xác minh",
    "UNVERIFIED": "Chưa xác minh",
    "VALID": "Còn hiệu lực",
    "EXPIRING_SOON": "Sắp hết hạn",
    "SHIPPING": "Đang giao hàng",
    "SHIPPED": "Đã xuất kho",
    "DISPATCHED": "Đã xuất kho",
    "PROCESSING": "Đang xử lý",
    "PENDING_CONFIRMATION": "Chờ xác nhận",
    "PENDING_ACCEPTANCE": "Chờ nghiệm thu",
    "COMPLETED_PENDING_ACCEPTANCE": "Chờ nghiệm thu",
    "PLANNED": "Đã lên lịch",
    "MATCHING": "Đang tìm thợ",
}


def _format_value(value: object, *, field_key: str | None = None) -> str:
    if isinstance(value, bool):
        return "Có" if value else "Không"
    if isinstance(value, int) and field_key in _MONEY_FIELDS:
        return _format_vnd(value)
    if isinstance(value, str) and value in _VI_ENUM_LABELS:
        return _VI_ENUM_LABELS[value]
    if isinstance(value, dict):
        return _format_fields(value)
    if isinstance(value, list):
        nested = [_format_fields(item) for item in value if isinstance(item, dict)]
        return " | ".join(part for part in nested if part)
    return str(value)


def _str_or_none(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _int_or_none(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _float_or_none(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def build_ui_blocks(
    evidence_refs: list[str],
    evidence: dict[str, ReadResult],
    registry: ReferenceRegistry,
    actor_id: str,
    *,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Deterministically build validated native UI blocks from verified tool evidence."""
    blocks: list[dict[str, Any]] = []
    for ref in evidence_refs:
        record = evidence.get(ref)
        if record is None or record.status.value != "OK":
            continue
        for row in record.items:
            if len(blocks) >= limit:
                return blocks
            block = _row_to_ui_block(record.operation, row, registry, actor_id)
            if block is not None:
                blocks.append(block)
    return blocks


def _row_to_ui_block(
    operation: str,
    row: dict[str, Any],
    registry: ReferenceRegistry,
    actor_id: str,
) -> dict[str, Any] | None:
    if operation in {"devices", "device_details"}:
        ref = _str_or_none(row.get("ref"))
        rid = (
            registry.resolve(ref, ResourceType.DEVICE, actor_id)
            if ref is not None
            else None
        )
        title = _str_or_none(row.get("name"))
        if title is None:
            return None
        sub_parts = [
            p
            for p in (
                _str_or_none(row.get("brand")),
                _str_or_none(row.get("model")),
                _str_or_none(row.get("deviceType")),
            )
            if p
        ]
        return {
            "type": "device_choice",
            "selection_ref": ref,
            "resource_id": str(rid) if rid is not None else None,
            "title": title,
            "subtitle": " · ".join(sub_parts) if sub_parts else None,
            "category": _str_or_none(row.get("deviceType")),
            "status": _str_or_none(row.get("status")),
        }

    if operation in {"services", "eligible_services"}:
        ref = _str_or_none(row.get("ref"))
        provider_ref = _str_or_none(row.get("providerRef"))
        rid = (
            registry.resolve(ref, ResourceType.OFFERING, actor_id)
            if ref is not None
            else None
        )
        pid = (
            registry.resolve(provider_ref, ResourceType.PROVIDER, actor_id)
            if provider_ref is not None
            else None
        )
        title = _str_or_none(row.get("name"))
        if title is None:
            return None
        price_type = _str_or_none(row.get("priceType"))
        price_vnd = (
            _int_or_none(row.get("fixedPriceVnd"))
            if price_type == "FIXED"
            else _int_or_none(row.get("basePrice"))
        )
        review_count = _int_or_none(row.get("providerReviewCount"))
        rating_avg = (
            _float_or_none(row.get("providerRatingAvg"))
            if (review_count or 0) > 0
            else None
        )
        return {
            "type": "service_card",
            "selection_ref": ref,
            "resource_id": str(rid) if rid is not None else None,
            "provider_id": str(pid) if pid is not None else None,
            "title": title,
            "subtitle": _str_or_none(row.get("providerName")),
            "category": _str_or_none(row.get("category")),
            "price_type": price_type,
            "price_vnd": price_vnd,
            "inspection_fee": _int_or_none(row.get("inspectionFee")),
            "rating_avg": rating_avg,
            "review_count": review_count,
            "duration_minutes": _int_or_none(row.get("durationMinutes")),
        }

    if operation == "products":
        ref = _str_or_none(row.get("ref"))
        rid = (
            registry.resolve(ref, ResourceType.PRODUCT, actor_id)
            if ref is not None
            else None
        )
        title = _str_or_none(row.get("name"))
        if title is None:
            return None
        review_count = _int_or_none(row.get("reviewCount"))
        rating_avg = (
            _float_or_none(row.get("ratingAvg")) if (review_count or 0) > 0 else None
        )
        return {
            "type": "product_card",
            "selection_ref": ref,
            "resource_id": str(rid) if rid is not None else None,
            "title": title,
            "subtitle": _str_or_none(row.get("merchantName")),
            "category": _str_or_none(row.get("category")),
            "price_vnd": _int_or_none(row.get("unitPrice")),
            "available_qty": _int_or_none(row.get("availableQty")),
            "installable": row.get("installable")
            if isinstance(row.get("installable"), bool)
            else None,
            "rating_avg": rating_avg,
            "review_count": review_count,
            "status": _str_or_none(row.get("status")),
        }

    if operation == "warranties":
        raw_cat = _str_or_none(row.get("warrantyCategory"))
        title = (
            _VI_ENUM_LABELS.get(raw_cat, raw_cat)
            if raw_cat is not None
            else "Hồ sơ bảo hành"
        )
        raw_issuer = _str_or_none(row.get("warrantyIssuer"))
        subtitle = (
            _VI_ENUM_LABELS.get(raw_issuer, raw_issuer)
            if raw_issuer is not None
            else None
        )
        raw_status = _str_or_none(row.get("validityStatus")) or _str_or_none(
            row.get("verificationStatus")
        )
        status = (
            _VI_ENUM_LABELS.get(raw_status, raw_status)
            if raw_status is not None
            else None
        )
        return {
            "type": "warranty_card",
            "title": title,
            "subtitle": subtitle,
            "status": status,
            "ends_on": _str_or_none(row.get("endsOn")),
        }

    if operation == "maintenance_schedules":
        title = _str_or_none(row.get("title")) or "Lịch bảo dưỡng định kỳ"
        return {
            "type": "maintenance_card",
            "title": title,
            "due_on": _str_or_none(row.get("dueOn")),
            "cadence_months": _int_or_none(row.get("cadenceMonths")),
            "status": _str_or_none(row.get("status")),
        }

    if operation in {"bookings", "booking_details"}:
        ref = _str_or_none(row.get("ref"))
        rid = (
            registry.resolve(ref, ResourceType.BOOKING, actor_id)
            if ref is not None
            else None
        )
        title = _str_or_none(row.get("serviceName")) or "Lịch hẹn dịch vụ"
        quoted = _int_or_none(row.get("quotedPrice"))
        price_vnd = (
            quoted if quoted is not None else _int_or_none(row.get("agreedFixedPrice"))
        )
        return {
            "type": "booking_card",
            "selection_ref": ref,
            "resource_id": str(rid) if rid is not None else None,
            "title": title,
            "subtitle": _str_or_none(row.get("providerName")),
            "status": _str_or_none(row.get("status")),
            "price_vnd": price_vnd,
            "scheduled_start": _str_or_none(row.get("preferredStart")),
        }

    if operation in {"orders", "order_details"}:
        ref = _str_or_none(row.get("ref"))
        rid = (
            registry.resolve(ref, ResourceType.ORDER, actor_id)
            if ref is not None
            else None
        )
        if rid is None:
            return None
        title = _str_or_none(row.get("merchantName")) or "Đơn hàng"
        sub_parts = [
            p
            for p in (
                _str_or_none(row.get("paymentMethod")),
                _str_or_none(row.get("paymentStatus")),
            )
            if p
        ]
        return {
            "type": "order_card",
            "selection_ref": ref,
            "resource_id": str(rid),
            "title": title,
            "subtitle": " · ".join(sub_parts) if sub_parts else None,
            "status": _str_or_none(row.get("status")),
            "price_vnd": _int_or_none(row.get("totalAmount")),
        }

    if operation in {"quotations", "revised_quotations"}:
        ref = _str_or_none(row.get("ref"))
        rid = (
            registry.resolve(ref, ResourceType.QUOTATION, actor_id)
            if ref is not None
            else None
        )
        if rid is None:
            return None
        version = _int_or_none(row.get("version"))
        base_title = (
            "Báo giá điều chỉnh"
            if operation == "revised_quotations"
            else "Báo giá dịch vụ"
        )
        title = f"{base_title} (v{version})" if version is not None else base_title
        sub_parts = [
            p
            for p in (
                _str_or_none(row.get("quoteKind")),
                _str_or_none(row.get("validUntil")),
            )
            if p
        ]
        request_ref = _str_or_none(row.get("requestRef"))
        request_id = (
            registry.resolve(request_ref, ResourceType.SERVICE_REQUEST, actor_id)
            if request_ref is not None
            else None
        )
        return {
            "type": "quotation_card",
            "selection_ref": ref,
            "resource_id": str(rid),
            "request_id": str(request_id) if request_id is not None else None,
            "title": title,
            "subtitle": " · ".join(sub_parts) if sub_parts else None,
            "status": _str_or_none(row.get("status")),
            "price_vnd": _int_or_none(row.get("totalDueAfterCredit")),
        }

    if operation == "maintenance_plan":
        title = _str_or_none(row.get("title"))
        device_ref = _str_or_none(row.get("device_ref"))
        if not title or device_ref is None:
            return None
        dev_id = registry.resolve(device_ref, ResourceType.DEVICE, actor_id)
        if dev_id is None:
            return None
        sched_ref = _str_or_none(row.get("schedule_ref"))
        sched_id = (
            registry.resolve(sched_ref, ResourceType.MAINTENANCE_SCHEDULE, actor_id)
            if sched_ref is not None
            else None
        )
        missing_info = (
            ["Cần chọn ngày đến hạn và chu kỳ"]
            if row.get("missing_information") is True
            else []
        )
        is_unverified = row.get("unverified") is True
        return {
            "type": "maintenance_plan",
            "title": title,
            "device_id": None if is_unverified else str(dev_id),
            "device_label": _str_or_none(row.get("device_name")),
            "resource_id": str(sched_id) if sched_id is not None else None,
            "subtitle": _str_or_none(row.get("reason")),
            "status": "UNVERIFIED"
            if is_unverified
            else _str_or_none(row.get("priority")),
            "due_on": _str_or_none(row.get("proposed_due_on")),
            "cadence_months": _int_or_none(row.get("cadence_months")),
            "missing_information": missing_info,
        }

    return None


def build_saved_address_blocks(
    addresses: list[dict[str, Any]], *, limit: int = 6
) -> list[dict[str, Any]]:
    """Deterministically build saved_address_choice cards from authenticated customer addresses."""
    blocks: list[dict[str, Any]] = []
    for row in addresses:
        if len(blocks) >= limit:
            break
        raw_id = _str_or_none(row.get("id"))
        if raw_id is None:
            continue
        title = (
            _str_or_none(row.get("label"))
            or _str_or_none(row.get("recipientName"))
            or "Địa chỉ đã lưu"
        )
        area_parts = [
            p
            for p in (
                _str_or_none(row.get("wardName")),
                _str_or_none(row.get("provinceName")),
            )
            if p
        ]
        subtitle = ", ".join(area_parts) if area_parts else None
        is_default = row.get("defaultShipping") is True
        blocks.append(
            {
                "type": "saved_address_choice",
                "resource_id": raw_id,
                "title": title,
                "subtitle": subtitle,
                "status": "DEFAULT" if is_default else None,
            }
        )
    return blocks


def _find_schedule_row(
    schedule_ref: str | None,
    evidence_refs: list[str],
    evidence: dict[str, ReadResult],
) -> dict[str, Any] | None:
    if not schedule_ref:
        return None
    for ref in evidence_refs:
        record = evidence.get(ref)
        if record is None or record.operation != "maintenance_schedules":
            continue
        for row in record.items:
            if row.get("ref") == schedule_ref:
                return row
    return None


def _find_device_label(
    device_ref: str | None,
    evidence_refs: list[str],
    evidence: dict[str, ReadResult],
) -> str | None:
    """Resolve displayed device label strictly from verified evidence (never model output)."""
    if not device_ref:
        return None
    for ref in evidence_refs:
        record = evidence.get(ref)
        if record is None or record.operation not in {"devices", "device_details"}:
            continue
        for row in record.items:
            if row.get("ref") == device_ref or record.operation == "device_details":
                name = _str_or_none(row.get("name"))
                if name:
                    return name
    return None


def build_maintenance_action_block(
    proposed: ProposedMaintenanceAction,
    evidence_refs: list[str],
    evidence: dict[str, ReadResult],
    registry: ReferenceRegistry,
    actor_id: str,
    *,
    reply_kind: str = "answer",
    requested_fields: list[str] | None = None,
) -> dict[str, Any] | None:
    """Build a fail-closed, actor-bound in-chat maintenance confirmation card."""
    if reply_kind != "answer" or requested_fields:
        return None

    if proposed.action == "set_maintenance_reminder":
        if not proposed.schedule_ref or proposed.desired_enabled is None:
            return None
        schedule_id = registry.resolve(
            proposed.schedule_ref, ResourceType.MAINTENANCE_SCHEDULE, actor_id
        )
        if schedule_id is None:
            return None
        matched_row = _find_schedule_row(proposed.schedule_ref, evidence_refs, evidence)
        if matched_row is None:
            return None
        current_enabled = (
            matched_row.get("reminderEnabled")
            if isinstance(matched_row.get("reminderEnabled"), bool)
            else None
        )
        if current_enabled is not None and current_enabled == proposed.desired_enabled:
            return None
        evidence_device_ref = _str_or_none(matched_row.get("deviceRef"))
        if evidence_device_ref is None:
            return None
        if proposed.device_ref and proposed.device_ref != evidence_device_ref:
            return None
        device_id = registry.resolve(evidence_device_ref, ResourceType.DEVICE, actor_id)
        if device_id is None:
            return None
        schedule_title = _str_or_none(matched_row.get("title")) or "Lịch bảo dưỡng"
        verified_label = _find_device_label(
            evidence_device_ref, evidence_refs, evidence
        )
        return {
            "type": "maintenance_action",
            "action": "set_maintenance_reminder",
            "resource_id": str(schedule_id),
            "device_id": str(device_id),
            "title": (
                "Bật nhắc bảo dưỡng"
                if proposed.desired_enabled
                else "Tắt nhắc bảo dưỡng"
            ),
            "subtitle": schedule_title,
            "device_label": verified_label,
            "current_enabled": current_enabled,
            "desired_enabled": proposed.desired_enabled,
            "requires_confirmation": True,
        }

    if proposed.action == "create_maintenance_schedule":
        title = _str_or_none(proposed.title)
        due_on = _str_or_none(proposed.due_on)
        if (
            not proposed.device_ref
            or not title
            or not due_on
            or proposed.cadence_months is None
        ):
            return None
        device_id = registry.resolve(proposed.device_ref, ResourceType.DEVICE, actor_id)
        if device_id is None:
            return None
        verified_label = _find_device_label(
            proposed.device_ref, evidence_refs, evidence
        )
        return {
            "type": "maintenance_action",
            "action": "create_maintenance_schedule",
            "device_id": str(device_id),
            "title": title,
            "device_label": verified_label,
            "cadence_months": proposed.cadence_months,
            "due_on": due_on,
            "desired_enabled": (
                True if proposed.desired_enabled is None else proposed.desired_enabled
            ),
            "reminder_lead_time_days": (
                7
                if proposed.reminder_lead_time_days is None
                else proposed.reminder_lead_time_days
            ),
            "requires_confirmation": True,
        }

    return None


def _matches_web_source_scope(
    record: VerifiedWebSource,
    *,
    actor_id: str | None,
    run_id: str | None,
    conversation_id: str | None,
) -> bool:
    if (
        record.actor_id is not None
        and actor_id is not None
        and record.actor_id != actor_id
    ):
        return False
    if record.run_id is not None and run_id is not None and record.run_id != run_id:
        return False
    return not (
        record.conversation_id is not None
        and conversation_id is not None
        and record.conversation_id != conversation_id
    )


def build_diagnostic_block(
    assessment: DiagnosticAssessment,
    *,
    force_hazard: bool = False,
    verified_web_sources: Mapping[str, VerifiedWebSource] | None = None,
    actor_id: str | None = None,
    run_id: str | None = None,
    conversation_id: str | None = None,
) -> dict[str, Any] | None:
    """Build a structured multimodal diagnostic card (no invented confidence scores).

    When ``safety_status == "hazard"`` (or ``force_hazard=True``), ``recommended_next_step``
    is deterministically replaced by ``_SAFETY_ESCALATION_TEXT`` so the UI card can never
    contradict the safety escalation reply.

    Citations are resolved STRICTLY server-side from ``verified_web_sources`` scoped to
    ``(actor_id, run_id, conversation_id)`` — LLM-supplied URLs, publishers, excerpts,
    applicable models, and ``official_source`` flags are never trusted directly.
    """
    is_hazard = force_hazard or assessment.safety_status == "hazard"
    if not is_hazard:
        _assert_diagnostic_no_unverified_business_claims(assessment)
    observations = [o.strip() for o in assessment.observations if o.strip()]
    causes = [c.strip() for c in assessment.possible_causes if c.strip()]
    missing = [m.strip() for m in assessment.missing_information if m.strip()]
    if not observations and not causes and not is_hazard:
        return None
    from homecare_ai.tools.web_search import is_valid_citation_url

    verified_sources: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    if verified_web_sources:
        url_index: dict[str, VerifiedWebSource] = {}
        for rec in verified_web_sources.values():
            if not _matches_web_source_scope(
                rec,
                actor_id=actor_id,
                run_id=run_id,
                conversation_id=conversation_id,
            ):
                continue
            if is_valid_citation_url(rec.url):
                url_index.setdefault(rec.url.strip(), rec)

        def _append_record(rec: VerifiedWebSource) -> None:
            if len(verified_sources) >= 5:
                return
            clean_url = rec.url.strip()
            if clean_url in seen_urls or not is_valid_citation_url(clean_url):
                return
            if not _matches_web_source_scope(
                rec,
                actor_id=actor_id,
                run_id=run_id,
                conversation_id=conversation_id,
            ):
                return
            seen_urls.add(clean_url)
            verified_sources.append(
                {
                    "title": rec.title.strip(),
                    "url": clean_url,
                    "publisher": _str_or_none(rec.publisher),
                    "excerpt": _str_or_none(rec.excerpt),
                    "retrieved_at": _str_or_none(rec.retrieved_at),
                    "applicable_models": _str_or_none(rec.applicable_models),
                    "official_source": bool(rec.official_source),
                }
            )

        for sid in assessment.source_ids:
            rec = verified_web_sources.get(sid.strip())
            if rec is not None:
                _append_record(rec)

        for src in assessment.sources:
            rec = url_index.get(src.url.strip())
            if rec is not None:
                _append_record(rec)

        if not verified_sources and not is_hazard:
            for rec in list(verified_web_sources.values())[:3]:
                _append_record(rec)

    return {
        "type": "diagnostic_card",
        "title": "Cảnh báo an toàn thiết bị"
        if is_hazard
        else "Đánh giá sơ bộ thiết bị",
        "observations": observations,
        "possible_causes": causes,
        "uncertainty": assessment.uncertainty,
        "safety_status": "hazard" if is_hazard else assessment.safety_status,
        "missing_information": missing,
        "recommended_next_step": (
            _SAFETY_ESCALATION_TEXT
            if is_hazard
            else _str_or_none(assessment.recommended_next_step)
        ),
        "sources": verified_sources,
    }


def build_quick_replies_block(
    *,
    reply_kind: str,
    requested_fields: list[str],
    ui_blocks: list[dict[str, Any]],
    subject_scope: str | None = None,
) -> dict[str, Any] | None:
    """Build 2–3 contextual follow-up action chips rendered as Tier 3 on Web & Android."""
    if reply_kind == "safety_escalation":
        # Preserve strict hazard contract: do not append extra blocks beyond diagnostic/service cards.
        return None
    if reply_kind == "abstention" or subject_scope in {"third_party", "out_of_domain"}:
        if subject_scope == "third_party":
            items = ["Xem đơn hàng của tôi", "Kiểm tra lịch hẹn của tôi"]
            return {"type": "quick_replies", "title": "Bạn có thể thử", "items": items}
        items = ["Tra cứu bảo hành", "Tìm thợ sửa chữa", "Xem đơn hàng của tôi"]
        return {"type": "quick_replies", "title": "Chủ đề hỗ trợ", "items": items}
    if reply_kind == "clarification":
        fields = set(requested_fields)
        if "preferred_window" in fields:
            items = ["Sáng mai (08:00–11:00)", "Chiều mai (13:30–17:00)"]
        elif "device" in fields or "symptoms" in fields:
            items = [
                "Kiểm tra máy lạnh phòng khách",
                "Vệ sinh bảo dưỡng định kỳ",
                "Máy chảy nước & kém lạnh",
            ]
        else:
            items = [
                "Vệ sinh máy lạnh định kỳ",
                "Sửa máy lạnh kém lạnh",
                "Bảo dưỡng máy lọc nước",
            ]
        return {"type": "quick_replies", "title": "Gợi ý nhanh", "items": items}
    if reply_kind == "no_match":
        items = [
            "Sáng mai (08:00–11:00)",
            "Chiều mai (13:30–17:00)",
            "Tìm dịch vụ phù hợp khác",
        ]
        return {"type": "quick_replies", "title": "Khung giờ gợi ý", "items": items}

    block_types = {str(b.get("type") or "") for b in ui_blocks}
    if "diagnostic_card" in block_types:
        items = ["Đặt thợ kiểm tra tận nơi", "Tìm linh kiện tương thích"]
    elif "service_card" in block_types:
        items = ["Xem khung giờ trống gần nhất", "So sánh các đơn vị phù hợp"]
    elif (
        "order_card" in block_types
        or "booking_card" in block_types
        or "quotation_card" in block_types
    ):
        items = ["Kiểm tra lịch hẹn sắp tới", "Xem đơn hàng gần nhất"]
    elif "warranty_card" in block_types:
        items = ["Tìm dịch vụ sửa chữa phù hợp", "Xem lịch bảo dưỡng định kỳ"]
    elif "product_card" in block_types:
        items = ["Tìm dịch vụ lắp đặt phù hợp", "Xem đơn hàng của tôi"]
    else:
        return None
    return {"type": "quick_replies", "title": "Bước tiếp theo", "items": items}
