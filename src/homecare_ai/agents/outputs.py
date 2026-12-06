from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from homecare_ai.tools.evidence import ReadResult

Mode = Literal["B", "C", "D"]
FieldName = Literal["device", "symptoms", "service", "booking", "request"]


class ReplyPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["answer", "clarification", "safety_escalation", "unavailable"]
    evidence_refs: list[str] = Field(default_factory=list, max_length=4)
    requested_field: FieldName | None = None


class Reply(BaseModel):
    kind: str
    text: str
    evidence_refs: list[str] = Field(default_factory=list)
    requested_field: FieldName | None = None


QUESTIONS = {
    "device": "Bạn đang muốn kiểm tra thiết bị nào?",
    "symptoms": "Thiết bị có triệu chứng gì, xuất hiện từ khi nào?",
    "service": "Bạn muốn sử dụng dịch vụ nào?",
    "booking": "Bạn muốn kiểm tra lịch hẹn nào?",
    "request": "Bạn muốn kiểm tra yêu cầu dịch vụ nào?",
}
LABELS = {
    "devices": "Thiết bị",
    "device_details": "Chi tiết thiết bị",
    "care_history": "Lịch sử chăm sóc",
    "warranties": "Hồ sơ bảo hành",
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
    "agreedFixedPrice": "Giá cố định đã thống nhất",
    "inspectionFee": "Phí kiểm tra",
    "inspectionFeePolicy": "Chính sách phí kiểm tra",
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
    "editableUntil": "Có thể sửa đến",
    "completionSummary": "Tóm tắt hoàn tất",
    "quotedPrice": "Giá báo",
    "startsOn": "Bắt đầu",
    "endsOn": "Kết thúc",
    "warrantyCategory": "Loại bảo hành",
    "warrantyIssuer": "Bên phát hành",
    "verificationStatus": "Xác minh",
    "validityStatus": "Hiệu lực",
}
ERRORS = {
    "EMPTY": "Trang này không có bản ghi.",
    "INVALID": "Tham số hoặc lựa chọn không hợp lệ.",
    "INACCESSIBLE": "Không thể truy cập dữ liệu này.",
    "REAUTH_REQUIRED": "Phiên hết hiệu lực hoặc không hợp lệ; cần đăng nhập lại.",
    "UNAVAILABLE": "Chưa thể xác minh dữ liệu từ HomeCare.",
}


def render_reply(plan: ReplyPlan, evidence: dict[str, ReadResult]) -> Reply:
    refs = plan.evidence_refs
    if len(set(refs)) != len(refs) or any(ref not in evidence for ref in refs):
        raise ValueError("Invalid evidence references")
    if plan.kind == "clarification":
        if not plan.requested_field or refs:
            raise ValueError("Clarification requires one field and no evidence")
        return Reply(
            kind=plan.kind,
            text=QUESTIONS[plan.requested_field],
            requested_field=plan.requested_field,
        )
    if plan.requested_field is not None:
        raise ValueError("Unexpected requested field")
    if plan.kind == "safety_escalation":
        if refs:
            raise ValueError("Unexpected evidence")
        return Reply(
            kind=plan.kind,
            text="Nếu có khói, mùi khét hoặc dấu hiệu điện nguy hiểm, hãy tránh tiếp xúc thiết bị và liên hệ kỹ thuật viên; ngắt nguồn chỉ khi có thể làm an toàn.",
        )
    if plan.kind == "unavailable":
        if refs:
            raise ValueError("Unexpected evidence")
        return Reply(
            kind=plan.kind,
            text="Mình chưa đủ thông tin đáng tin cậy để trả lời hoặc thực hiện yêu cầu này.",
        )
    if not refs:
        raise ValueError("An answer requires evidence")
    blocks = []
    for ref in refs:
        record = evidence[ref]
        lines = [LABELS[record.operation]]
        if record.status != "OK":
            lines.append(ERRORS[record.status])
        else:
            for row in record.items:
                lines.append(
                    "• "
                    + "; ".join(
                        f"{FIELDS[k]}: {v}" for k, v in row.items() if k in FIELDS
                    )
                )
        if record.page is not None:
            lines.append(f"Trang {record.page}; tổng số trang: {record.total_pages}.")
        if record.truncated:
            lines.append("Đã giới hạn phần hiển thị ở 20 mục đầu của trang.")
        if record.operation == "warranties":
            lines.append(
                "Hồ sơ bảo hành không đồng nghĩa yêu cầu bảo hành đã được chấp nhận."
            )
        blocks.append("\n".join(lines))
    return Reply(kind=plan.kind, text="\n\n".join(blocks), evidence_refs=refs)
