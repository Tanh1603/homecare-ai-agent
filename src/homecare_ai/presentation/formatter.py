"""Single source of truth for Vietnamese enum labels, VND currency, Asia/Ho_Chi_Minh dates, and badge variants."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
BadgeVariant = Literal[
    "default", "secondary", "outline", "success", "warning", "destructive"
]

_ISO_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$"
)

VI_ENUM_LABELS: dict[str, str] = {
    # Device types
    "AIR_CONDITIONER": "Máy lạnh",
    "AC": "Máy lạnh",
    "WATER_PURIFIER": "Máy lọc nước",
    "WASHING_MACHINE": "Máy giặt",
    "FRIDGE": "Tủ lạnh",
    "REFRIGERATOR": "Tủ lạnh",
    "WATER_HEATER": "Máy nước nóng",
    # General / Device / Schedule statuses
    "ACTIVE": "Đang hoạt động",
    "INACTIVE": "Ngừng hoạt động",
    "DEFAULT": "Mặc định",
    # Order / Booking / Quotation statuses
    "CONFIRMED": "Đã xác nhận",
    "PENDING": "Chờ xử lý",
    "PENDING_CONFIRMATION": "Chờ xác nhận",
    "PENDING_PAYMENT": "Chờ thanh toán",
    "PENDING_ACCEPTANCE": "Chờ nghiệm thu",
    "COMPLETED_PENDING_ACCEPTANCE": "Chờ nghiệm thu",
    "REQUESTED": "Chờ tiếp nhận",
    "ACCEPTED": "Đã tiếp nhận",
    "ASSIGNED": "Đã điều phối",
    "PLANNED": "Đã lên lịch",
    "MATCHING": "Đang tìm thợ",
    "IN_PROGRESS": "Đang thực hiện",
    "WAITING_FOR_PARTS": "Đang chờ linh kiện",
    "PROCESSING": "Đang xử lý",
    "SHIPPING": "Đang giao hàng",
    "SHIPPED": "Đã xuất kho",
    "DISPATCHED": "Đã xuất kho",
    "DELIVERED": "Đã giao hàng",
    "FULFILLED": "Đã hoàn tất giao hàng",
    "PARTIALLY_FULFILLED": "Giao hàng một phần",
    "COMPLETED": "Hoàn thành",
    "CANCELLED": "Đã hủy",
    "EXPIRED": "Đã hết hạn",
    "REFUNDED": "Đã hoàn tiền",
    "RETURN_REQUESTED": "Đang yêu cầu trả hàng",
    "APPROVED": "Đã duyệt",
    "REJECTED": "Đã từ chối",
    "PAID": "Đã thanh toán",
    "UNPAID": "Chưa thanh toán",
    "FAILED": "Thất bại",
    "DISPUTED": "Đang tranh chấp",
    # Service & quote kinds
    "DIAGNOSTIC": "Khảo sát",
    "REPAIR": "Sửa chữa",
    "MAINTENANCE": "Bảo dưỡng",
    "INSTALLATION": "Lắp đặt",
    "EMERGENCY_HOME_REPAIR": "Sửa chữa khẩn cấp tại nhà",
    "INITIAL": "Báo giá ban đầu",
    "REVISED": "Báo giá điều chỉnh",
    "FIXED": "Giá cố định",
    "QUOTE_REQUIRED": "Khảo sát & báo giá",
    # Inspection fee policies
    "NO_FEE": "Miễn phí khảo sát",
    "CREDIT_FULL": "Khấu trừ 100% khi thi công",
    "WAIVED_ON_PROCEED": "Miễn phí khi đồng ý thi công",
    "NON_CREDITABLE": "Không khấu trừ vào chi phí thi công",
    # Warranty enums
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
    # Payment methods
    "COD": "Thanh toán khi nhận hàng (COD)",
    "VNPAY": "VNPAY",
    # Priority levels
    "HIGH": "Ưu tiên cao",
    "MEDIUM": "Ưu tiên trung bình",
    "LOW": "Ưu tiên thấp",
}

_SUCCESS_STATUSES = frozenset(
    {
        "ACTIVE",
        "CONFIRMED",
        "COMPLETED",
        "DELIVERED",
        "FULFILLED",
        "APPROVED",
        "PAID",
        "VERIFIED",
        "VALID",
        "Đang hoạt động",
        "Đã xác nhận",
        "Hoàn thành",
        "Đã giao hàng",
        "Đã hoàn tất giao hàng",
        "Đã duyệt",
        "Đã thanh toán",
        "Đã xác minh",
        "Còn hiệu lực",
    }
)
_WARNING_STATUSES = frozenset(
    {
        "PENDING",
        "PENDING_CONFIRMATION",
        "PENDING_PAYMENT",
        "PENDING_ACCEPTANCE",
        "COMPLETED_PENDING_ACCEPTANCE",
        "REQUESTED",
        "WAITING_FOR_PARTS",
        "EXPIRING_SOON",
        "UNPAID",
        "UNVERIFIED",
        "RETURN_REQUESTED",
        "Chờ xử lý",
        "Chờ xác nhận",
        "Chờ thanh toán",
        "Chờ nghiệm thu",
        "Đang chờ linh kiện",
        "Sắp hết hạn",
        "Chưa thanh toán",
        "Chưa xác minh",
        "Đang yêu cầu trả hàng",
    }
)
_DESTRUCTIVE_STATUSES = frozenset(
    {
        "CANCELLED",
        "EXPIRED",
        "REJECTED",
        "FAILED",
        "DISPUTED",
        "Đã hủy",
        "Đã hết hạn",
        "Đã từ chối",
        "Thất bại",
        "Đang tranh chấp",
    }
)


def safe_enum_label(raw: str | None) -> str | None:
    """Translate a known uppercase backend enum into natural Vietnamese; preserve unknown text."""
    if raw is None:
        return None
    stripped = raw.strip()
    if not stripped:
        return None
    return VI_ENUM_LABELS.get(stripped, VI_ENUM_LABELS.get(stripped.upper(), stripped))


def format_vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".") + " đ"


def format_vn_datetime(raw: str | None) -> str | None:
    """Format full ISO-8601 UTC timestamps into DD/MM/YYYY HH:mm (Asia/Ho_Chi_Minh).

    Date-only strings (e.g. ``2027-06-30``) are returned untouched so existing date
    fields remain ISO-compatible for calendars and tests.
    """
    if raw is None:
        return None
    stripped = raw.strip()
    if not _ISO_DATETIME_RE.match(stripped):
        return stripped or None
    try:
        normalized = stripped[:-1] + "+00:00" if stripped.endswith("Z") else stripped
        dt = datetime.fromisoformat(normalized).astimezone(VIETNAM_TZ)
        return dt.strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return stripped


def badge_variant_for_status(raw_status: str | None) -> BadgeVariant:
    if not raw_status:
        return "outline"
    key = raw_status.strip()
    upper = key.upper()
    if key in _SUCCESS_STATUSES or upper in _SUCCESS_STATUSES:
        return "success"
    if key in _DESTRUCTIVE_STATUSES or upper in _DESTRUCTIVE_STATUSES:
        return "destructive"
    if key in _WARNING_STATUSES or upper in _WARNING_STATUSES:
        return "warning"
    return "secondary"
