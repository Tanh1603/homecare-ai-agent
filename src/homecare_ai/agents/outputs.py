from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from homecare_ai.tools.evidence import ReadResult
from homecare_ai.tools.references import ReferenceRegistry, ResourceType

Mode = Literal["B", "C", "D"]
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


class ReplyPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: ReplyKind
    evidence_refs: list[str] = Field(default_factory=list, max_length=4)
    requested_field: FieldName | None = None
    requested_fields: list[FieldName] = Field(default_factory=list, max_length=4)


class Reply(BaseModel):
    kind: str
    text: str
    evidence_refs: list[str] = Field(default_factory=list)
    requested_field: FieldName | None = None
    requested_fields: list[FieldName] = Field(default_factory=list)


class WorkerResult(BaseModel):
    """Typed non-authoritative evidence summary returned by C/D read-only workers."""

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
    unmet_fields: list[FieldName] = Field(default_factory=list, max_length=4)
    uncertainty: str | None = Field(default=None, max_length=300)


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
    "devices": "Thiết bị",
    "device_details": "Chi tiết thiết bị",
    "care_history": "Lịch sử chăm sóc",
    "warranties": "Hồ sơ bảo hành",
    "maintenance_schedules": "Lịch bảo dưỡng định kỳ",
    "services": "Dịch vụ",
    "eligible_services": "Dịch vụ phù hợp khu vực",
    "requests": "Yêu cầu dịch vụ",
    "request_details": "Chi tiết yêu cầu",
    "quotations": "Báo giá",
    "revised_quotations": "Báo giá điều chỉnh",
    "bookings": "Lịch hẹn",
    "booking_details": "Chi tiết lịch hẹn",
    "payment_summary": "Tóm tắt thanh toán",
    "review_eligibility": "Điều kiện đánh giá",
    "service_review": "Đánh giá dịch vụ",
    "products": "Sản phẩm & linh kiện",
    "part_compatibility": "Tương thích linh kiện",
    "orders": "Đơn hàng",
    "order_details": "Chi tiết đơn hàng",
    "order_returns": "Yêu cầu trả hàng & hoàn tiền",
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


def render_reply(plan: ReplyPlan, evidence: dict[str, ReadResult]) -> Reply:
    refs = plan.evidence_refs
    if len(set(refs)) != len(refs) or any(ref not in evidence for ref in refs):
        raise ValueError("Invalid evidence references")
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
        )
    if fields:
        raise ValueError("Unexpected requested field")
    if plan.kind == "safety_escalation":
        if refs:
            raise ValueError("Unexpected evidence")
        return Reply(
            kind=plan.kind,
            text="Nếu có khói, mùi khét hoặc dấu hiệu điện nguy hiểm, hãy tránh tiếp xúc thiết bị và liên hệ kỹ thuật viên; ngắt nguồn chỉ khi có thể làm an toàn.",
        )
    if plan.kind == "abstention":
        if refs:
            raise ValueError("Unexpected evidence")
        return Reply(
            kind=plan.kind,
            text="Mình chưa đủ thông tin xác thực để kết luận hoặc tư vấn tiếp.",
        )
    if plan.kind == "unavailable":
        if refs:
            raise ValueError("Unexpected evidence")
        return Reply(
            kind=plan.kind,
            text="Mình chưa đủ thông tin đáng tin cậy để trả lời hoặc thực hiện yêu cầu này.",
        )
    if not refs:
        raise ValueError(f"{plan.kind} requires evidence")
    statuses = [evidence[ref].status for ref in refs]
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
        )
    if all(status == "EMPTY" for status in statuses):
        return Reply(
            kind="no_match",
            text="Không tìm thấy bản ghi hoặc đơn vị phù hợp với yêu cầu hiện tại.",
            evidence_refs=refs,
        )
    if plan.kind == "no_match":
        raise ValueError("no_match requires confirmed empty evidence")
    effective_kind = plan.kind
    blocks = []
    for ref in refs:
        record = evidence[ref]
        lines = [LABELS[record.operation]]
        if record.status != "OK":
            lines.append(ERRORS[record.status])
        else:
            for row in record.items:
                rendered = _format_fields(row)
                if rendered:
                    lines.append(f"• {rendered}")
        if record.page is not None:
            lines.append(f"Trang {record.page}; tổng số trang: {record.total_pages}.")
        if record.truncated:
            lines.append("Đã giới hạn phần hiển thị ở 20 mục đầu của trang.")
        if record.operation == "warranties":
            lines.append(
                "Hồ sơ bảo hành không đồng nghĩa yêu cầu bảo hành đã được chấp nhận."
            )
        blocks.append("\n".join(lines))
    return Reply(kind=effective_kind, text="\n\n".join(blocks), evidence_refs=refs)


def _format_fields(row: dict[str, object]) -> str:
    parts: list[str] = []
    for k, v in row.items():
        if k not in FIELDS or v is None:
            continue
        formatted = _format_value(v)
        if formatted:
            parts.append(f"{FIELDS[k]}: {formatted}")
    return "; ".join(parts)


def _format_value(value: object) -> str:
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
        title = _str_or_none(row.get("warrantyCategory")) or "Hồ sơ bảo hành"
        return {
            "type": "warranty_card",
            "title": title,
            "subtitle": _str_or_none(row.get("warrantyIssuer")),
            "status": _str_or_none(row.get("validityStatus"))
            or _str_or_none(row.get("verificationStatus")),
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
        return {
            "type": "booking_card",
            "selection_ref": ref,
            "resource_id": str(rid) if rid is not None else None,
            "title": title,
            "subtitle": _str_or_none(row.get("providerName")),
            "status": _str_or_none(row.get("status")),
            "price_vnd": _int_or_none(row.get("quotedPrice"))
            or _int_or_none(row.get("agreedFixedPrice")),
            "scheduled_start": _str_or_none(row.get("preferredStart")),
        }

    return None
