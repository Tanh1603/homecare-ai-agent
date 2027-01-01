"""Server-Owned 3-Tier Presentation Composer: lead_text + structured ui_blocks + quick_replies.

Eliminates duplicated lead-extraction regexes on Web and Android by computing ``lead_text``
once on the server from the verified reply text, reply_kind, and structured ``ui_blocks``.
"""

from __future__ import annotations

import re
from typing import Any

_STRUCTURED_BLOCK_TYPES = frozenset(
    {
        "service_card",
        "product_card",
        "warranty_card",
        "maintenance_card",
        "maintenance_plan",
        "maintenance_action",
        "diagnostic_card",
        "booking_card",
        "order_card",
        "quotation_card",
        "device_choice",
        "saved_address_choice",
    }
)

_SECTION_HEADER_LINES = frozenset(
    {
        "dịch vụ",
        "dịch vụ phù hợp khu vực",
        "sản phẩm & linh kiện",
        "thiết bị của bạn",
        "hồ sơ bảo hành",
        "lịch bảo dưỡng",
        "lịch hẹn dịch vụ",
        "đơn hàng",
        "báo giá",
        "báo giá điều chỉnh",
        "kế hoạch bảo dưỡng",
        "đánh giá sơ bộ thiết bị",
        "cảnh báo an toàn thiết bị",
    }
)

_BOILERPLATE_TAIL_RE = re.compile(
    r"^(?:trang\s+\d+/\d+\.?|bạn có thể mở thẻ bên dưới.*|đã giới hạn phần hiển thị.*)$",
    re.IGNORECASE,
)


def _has_structured_cards(ui_blocks: list[dict[str, Any]]) -> bool:
    return any(str(b.get("type") or "") in _STRUCTURED_BLOCK_TYPES for b in ui_blocks)


def _default_lead_for_blocks(ui_blocks: list[dict[str, Any]]) -> str:
    counts: dict[str, int] = {}
    has_out_of_coverage = False
    has_unverified_slot = False
    for blk in ui_blocks:
        btype = str(blk.get("type") or "")
        counts[btype] = counts.get(btype, 0) + 1
        if btype == "service_card":
            if blk.get("coverage_matched") is False:
                has_out_of_coverage = True
            if blk.get("slot_verified") is False:
                has_unverified_slot = True

    if counts.get("diagnostic_card"):
        return "Mình đã tổng hợp nhận định sơ bộ và hướng xử lý an toàn ở thẻ bên dưới."
    if counts.get("warranty_card") and counts.get("service_card"):
        return (
            f"Đã kiểm tra thông tin bảo hành và tìm thấy {counts['service_card']} "
            "gói dịch vụ phù hợp bên dưới."
        )
    if counts.get("service_card"):
        base = f"Tìm thấy {counts['service_card']} gói dịch vụ phù hợp cho yêu cầu của bạn."
        if has_out_of_coverage:
            base += " Các mục bên dưới hiện ngoài khu vực phục vụ nên chỉ hiển thị để tham khảo."
        elif has_unverified_slot:
            base += " Hệ thống chưa kiểm tra được lịch trống theo giờ chính xác; bạn hãy chọn khung giờ phù hợp khi đặt lịch."
        return base
    if counts.get("order_card"):
        return f"Các đơn hàng gần nhất thuộc tài khoản của bạn ({counts['order_card']} đơn):"
    if counts.get("booking_card") or counts.get("quotation_card"):
        return "Thông tin lịch hẹn và báo giá thuộc tài khoản của bạn:"
    if counts.get("warranty_card"):
        return "Kết quả tra cứu thông tin bảo hành thiết bị của bạn:"
    if counts.get("product_card"):
        return f"Tìm thấy {counts['product_card']} sản phẩm/linh kiện phù hợp bên dưới."
    if counts.get("maintenance_plan") or counts.get("maintenance_card"):
        return "Kế hoạch và lịch bảo dưỡng thiết bị của bạn đã được tổng hợp bên dưới."
    if counts.get("device_choice"):
        return "Chọn thiết bị tương ứng bên dưới để tiếp tục kiểm tra chi tiết."
    if counts.get("saved_address_choice"):
        return "Chọn địa chỉ phục vụ bên dưới để lọc đúng đơn vị trong khu vực của bạn."
    return "Thông tin chi tiết đã được tổng hợp trong các thẻ bên dưới."


def compose_lead_text(
    reply_text: str | None,
    ui_blocks: list[dict[str, Any]],
    *,
    reply_kind: str | None = None,
) -> str | None:
    """Compute a concise 1–2 line lead-in when structured cards exist; return full text otherwise."""
    raw = (reply_text or "").strip()
    if not raw:
        return None
    if reply_kind == "safety_escalation" or not _has_structured_cards(ui_blocks):
        return raw

    kept: list[str] = []
    for line in raw.splitlines():
        trimmed = line.strip()
        if not trimmed:
            continue
        if trimmed.startswith(("•", "-", "*")):
            continue
        if trimmed.casefold().rstrip(":") in _SECTION_HEADER_LINES:
            continue
        if _BOILERPLATE_TAIL_RE.match(trimmed):
            continue
        kept.append(trimmed)
        if len(kept) >= 2:
            break

    if kept:
        lead = " ".join(kept)
        if len(lead) > 260:
            lead = lead[:259].rstrip() + "…"
        return lead
    return _default_lead_for_blocks(ui_blocks)


def compose_quick_replies(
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
            return {
                "type": "quick_replies",
                "title": "Bạn có thể thử",
                "items": ["Xem đơn hàng của tôi", "Kiểm tra lịch hẹn của tôi"],
            }
        return {
            "type": "quick_replies",
            "title": "Chủ đề hỗ trợ",
            "items": ["Tra cứu bảo hành", "Tìm thợ sửa chữa", "Xem đơn hàng của tôi"],
        }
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
        return {
            "type": "quick_replies",
            "title": "Khung giờ gợi ý",
            "items": [
                "Sáng mai (08:00–11:00)",
                "Chiều mai (13:30–17:00)",
                "Tìm dịch vụ phù hợp khác",
            ],
        }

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
