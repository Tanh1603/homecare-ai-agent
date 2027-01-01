"""Deterministic 0 ms Intent Router classifying each turn into 5 bounded workflow branches."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from homecare_ai.capabilities.services import detect_off_hours_time

WorkflowBranch = Literal[
    "discovery",
    "diagnosis",
    "account_lookup",
    "maintenance",
    "safety_refusal",
]

_HAZARD_SIGNAL_RE = re.compile(
    r"(?i)(?:"
    r"mùi\s+gas|mui\s+gas|xì\s+gas|xi\s+gas|rò\s+gas|ro\s+gas|bình\s+gas|binh\s+gas|bếp\s+gas|bep\s+gas"
    r"|rò\s+điện|ro\s+dien|giật\s+(?:điện|nhẹ)|giat\s+(?:dien|nhe)"
    r"|bốc\s+khói|boc\s+khoi|mùi\s+khét|mui\s+khet|cháy\s+khét|chay\s+khet|bị\s+cháy|bi\s+chay|tia\s+lửa|tia\s+lua|chập\s+điện|chap\s+dien"
    r")"
)
_MAINTENANCE_RE = re.compile(
    r"(?i)(?:lập\s+kế\s+hoạch\s+bảo\s+(?:dưỡng|trì)|kế\s+hoạch\s+bảo\s+(?:dưỡng|trì)|"
    r"lịch\s+bảo\s+(?:dưỡng|trì)|tất\s+cả\s+thiết\s+bị|6\s+tháng|12\s+tháng|3\s+tháng|"
    r"nhắc\s+lịch\s+bảo\s+(?:dưỡng|trì)|bật\s+nhắc\s+nhở|tắt\s+nhắc\s+nhở)"
)
_ACCOUNT_LOOKUP_RE = re.compile(
    r"(?i)(?:đơn\s+hàng|don\s+hang|đổi\s+trả|doi\s+tra|báo\s+giá|bao\s+gia|"
    r"lịch\s+hẹn|lich\s+hen|lịch\s+đặt|lich\s+dat|đánh\s+giá|danh\s+gia|"
    r"bảo\s+hành|bao\s+hanh|lần\s+cuối\s+bảo\s+dưỡng|thiết\s+bị\s+nào)"
)
_DISCOVERY_RE = re.compile(
    r"(?i)(?:tìm\s+thợ|tim\s+tho|tìm\s+dịch\s+vụ|tim\s+dich\s+vu|có\s+thợ|co\s+tho|"
    r"đặt\s+lịch|dat\s+lich|dưới\s+\d+|duoi\s+\d+|trên\s+\d+\s+sao|mua\s+|"
    r"lõi\s+lọc|loi\s+loc|linh\s+kiện|linh\s+kien|tương\s+thích|tuong\s+thich|bơm\s+xả|tụ\s+khởi\s+động)"
)
_DIAGNOSIS_RE = re.compile(
    r"(?i)(?:không\s+mát|khong\s+mat|không\s+lạnh|khong\s+lanh|gió\s+nóng|gio\s+nong|"
    r"chảy\s+nước|chay\s+nuoc|báo\s+lỗi|bao\s+loi|nháy\s+đèn|nhay\s+den|"
    r"kêu\s+to|keu\s+to|hỏng\s+gì|hong\s+gi|bị\s+sao|bi\s+sao|chẩn\s+đoán|chan\s+doan)"
)


_VAGUE_PRICE_OR_BOOK_RE = re.compile(
    r"(?i)(?:"
    r"^\s*(?:giá|gia|chi\s+phí|chi\s+phi|tốn|ton|hết|het)\s+(?:sửa|sua|bảo\s+dưỡng|bao\s+duong)?.*(?:bao\s+nhiêu|bao\s+nhieu|bn\s+tiền|bn\s+tien|nhiêu\s+tiền)\??\s*$"
    r"|^\s*(?:nhà\s+tôi\s+có\s+)?(?:máy|thiết\s+bị)\s+bị\s+hư.*(?:bao\s+nhiêu|bao\s+nhieu|tốn|ton)\??\s*$"
    r"|^\s*(?:đặt|dat|gọi|goi|tìm|tim)\s+(?:thợ|tho|dịch\s+vụ|dich\s+vu)(?:\s+(?:giúp|giup|cho)\s+(?:tôi|toi|mình|minh))?(?:\s+(?:nhé|nhe|với|voi|đi|di))?[.!?]?\s*$"
    r")"
)
_SPECIFIC_INTENT_OVERRIDE_RE = re.compile(
    r"(?i)(?:không\s+mát|khong\s+mat|không\s+lạnh|khong\s+lanh|chảy\s+nước|chay\s+nuoc|"
    r"báo\s+lỗi|bao\s+loi|kêu\s+to|keu\s+to|bị\s+cháy|bi\s+chay|mùi\s+khét|mui\s+khet|"
    r"rò\s+điện|ro\s+dien|mùi\s+gas|mui\s+gas|dưới\s+\d+|duoi\s+\d+|trên\s+\d+\s+sao|"
    r"gần\s+nhà|gan\s+nha|gần\s+tôi|gan\s+toi|quanh\s+đây|quanh\s+day|"
    r"bảo\s+hành|bao\s+hanh|vệ\s+sinh|ve\s+sinh|nạp\s+gas|nap\s+gas|lắp\s+đặt|lap\s+dat|"
    r"lõi\s+lọc|loi\s+loc|đơn\s+hàng|don\s+hang|lịch\s+hẹn|lich\s+hen|daikin|panasonic|lg|samsung|toshiba|sharp)"
)


def off_hours_disclosure(off_hours_phrase: str) -> str:
    """Deterministic Vietnamese disclosure when Backend has no live time-slot API."""
    return (
        f"Hệ thống hiện chưa thể xác nhận lịch trống kỹ thuật viên theo giờ cụ thể, "
        f"và khung {off_hours_phrase} nằm ngoài giờ phục vụ thông thường (07:00–21:00). "
        "Bạn có thể tham khảo các gói dịch vụ phù hợp khu vực bên dưới và chọn khung giờ "
        "sáng (08:00–11:00) hoặc chiều (13:30–17:00) khi gửi yêu cầu đặt lịch."
    )


def build_vague_clarification(
    message: str,
    *,
    has_image: bool = False,
    history_len: int = 0,
) -> tuple[str, list[str]] | None:
    """Return a concise 2-question clarification with 0 tool calls for underspecified first turns."""
    if has_image or history_len > 0:
        return None
    text = (message or "").strip()
    if not text or len(text) > 120:
        return None
    if _HAZARD_SIGNAL_RE.search(text) or _SPECIFIC_INTENT_OVERRIDE_RE.search(text):
        return None
    if not _VAGUE_PRICE_OR_BOOK_RE.search(text):
        return None
    if re.search(r"(?i)máy\s+lạnh|may\s+lanh|điều\s+hòa|dieu\s+hoa", text):
        ac_msg = (
            "Chi phí sửa máy lạnh phụ thuộc vào tình trạng lỗi và gói dịch vụ. "
            "Bạn cho mình thêm 2 thông tin để tra đúng bảng giá và đơn vị trong khu vực nhé:\n"
            "- Biểu hiện hiện tại: không lạnh, chảy nước, kêu to hay báo mã lỗi trên dàn lạnh?\n"
            "- Thiết bị áp dụng: kiểm tra cho máy lạnh đã lưu trong nhà hay một máy khác?"
        )
        return ac_msg, ["device", "symptoms"]
    generic_msg = (
        "Mình sẵn sàng hỗ trợ tra cứu chi phí và gợi ý thợ phù hợp trong khu vực của bạn. "
        "Bạn cho mình thêm 2 thông tin ngắn gọn nhé:\n"
        "- Loại thiết bị cần hỗ trợ (máy lạnh, máy giặt, tủ lạnh, máy lọc nước...)?\n"
        "- Tình trạng hiện tại hoặc nhu cầu cụ thể (vệ sinh, bảo dưỡng định kỳ hay sửa sự cố)?"
    )
    return generic_msg, ["device", "symptoms"]


@dataclass(frozen=True)
class RouteDecision:
    branch: WorkflowBranch
    off_hours_phrase: str | None = None
    has_hazard_signal: bool = False
    reason: str = ""

    def prompt_directive(self) -> str:
        """Compact runtime hint appended to the turn prompt for bounded branch execution."""
        notes: list[str] = [f"[workflow_branch={self.branch}]"]
        if self.off_hours_phrase:
            notes.append(
                f"[slot_honesty_required off_hours={self.off_hours_phrase!r}: "
                "Hệ thống hiện CHƯA có API kiểm tra lịch trống kỹ thuật viên theo giờ cụ thể "
                "và khung giờ này nằm ngoài giờ phục vụ thông thường (07:00–21:00). "
                "BẮT BUỘC nêu rõ trong customer_note_vi rằng chưa thể xác nhận có thợ lúc "
                f"{self.off_hours_phrase}, gợi ý khách chọn khung giờ sáng/chiều thông thường, "
                "và CHỈ hiển thị dịch vụ khớp vùng phủ (ConfirmedArea).]"
            )
        if self.has_hazard_signal:
            notes.append(
                "[hazard_priority=true: Nếu là rò rỉ gas/mùi gas, TUYỆT ĐỐI cấm bật quạt hút mùi, "
                "công tắc điện hoặc nguồn lửa; ưu tiên khóa van gas, mở cửa thông gió tự nhiên và rời khỏi khu vực.]"
            )
        if self.branch == "maintenance":
            notes.append(
                "[maintenance_plan_required: Với yêu cầu lập kế hoạch bảo dưỡng nhiều thiết bị / theo 3-6-12 tháng, "
                "BẮT BUỘC gọi delegate_maintenance_planning NGAY trong 1 bước — KHÔNG gọi lặp lại get_maintenance_schedules từng thiết bị.]"
            )
        return " ".join(notes)


def route_turn(
    message: str,
    *,
    has_image: bool = False,
    policy_allowed: bool = True,
) -> RouteDecision:
    """Classify a customer turn into one of 5 bounded workflows in <1 ms."""
    if not policy_allowed:
        return RouteDecision(branch="safety_refusal", reason="preflight_policy_refused")

    off_hours = detect_off_hours_time(message)
    has_hazard = bool(_HAZARD_SIGNAL_RE.search(message or ""))

    if has_hazard:
        return RouteDecision(
            branch="diagnosis",
            off_hours_phrase=off_hours,
            has_hazard_signal=True,
            reason="hazard_signal",
        )
    if has_image:
        return RouteDecision(
            branch="diagnosis",
            off_hours_phrase=off_hours,
            reason="image_attached",
        )
    if _MAINTENANCE_RE.search(message or ""):
        return RouteDecision(
            branch="maintenance",
            off_hours_phrase=off_hours,
            reason="maintenance_planning_intent",
        )
    if _DISCOVERY_RE.search(message or ""):
        return RouteDecision(
            branch="discovery",
            off_hours_phrase=off_hours,
            reason="service_or_product_discovery",
        )
    if _ACCOUNT_LOOKUP_RE.search(message or ""):
        return RouteDecision(
            branch="account_lookup",
            off_hours_phrase=off_hours,
            reason="account_resource_lookup",
        )
    if _DIAGNOSIS_RE.search(message or ""):
        return RouteDecision(
            branch="diagnosis",
            off_hours_phrase=off_hours,
            reason="symptom_or_error_code",
        )
    return RouteDecision(
        branch="discovery",
        off_hours_phrase=off_hours,
        reason="default_discovery",
    )
