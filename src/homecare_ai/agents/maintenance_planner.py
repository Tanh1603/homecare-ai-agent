"""Deterministic calendar arithmetic and multi-device maintenance planning (Phase 05)."""

from __future__ import annotations

import calendar
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any


def add_months(base: date, months: int) -> date:
    """Add calendar months while clamping cleanly to month-end and leap years."""
    if months < 0:
        raise ValueError("months must be non-negative")
    total_months = (base.year * 12 + (base.month - 1)) + months
    year, month_zero = divmod(total_months, 12)
    month = month_zero + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(base.day, last_day))


def build_multi_device_plan(
    devices: Sequence[Mapping[str, Any]],
    schedules_by_device: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    today: date,
    horizon_months: int = 6,
    unavailable_devices: set[str] | frozenset[str] | None = None,
    incomplete_devices: set[str] | frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Build a prioritized, deterministic maintenance plan across owned active devices.

    Never invents manufacturer intervals or prices. Excludes archived devices.
    Devices whose schedules could not be verified (API error/timeout) are marked
    ``unverified=True`` so callers never propose duplicate creation from missing data.
    """
    if horizon_months not in {3, 6, 12} and not (1 <= horizon_months <= 24):
        raise ValueError("horizon_months must be between 1 and 24")
    horizon_end = add_months(today, horizon_months)
    unavail = unavailable_devices or frozenset()
    incomp = incomplete_devices or frozenset()
    items: list[dict[str, Any]] = []

    for device in devices:
        if str(device.get("status") or "").upper() == "ARCHIVED":
            continue
        dev_ref = device.get("ref")
        dev_name = str(device.get("name") or "Thiết bị")
        if not isinstance(dev_ref, str) or not dev_ref:
            continue
        if dev_ref in unavail:
            items.append(
                {
                    "device_ref": dev_ref,
                    "device_name": dev_name,
                    "title": f"Lịch bảo dưỡng {dev_name}",
                    "proposed_due_on": None,
                    "cadence_months": None,
                    "priority": "UNVERIFIED",
                    "reason": "Chưa thể xác minh lịch bảo dưỡng từ hệ thống; không đề xuất tạo mới để tránh trùng lặp.",
                    "has_existing_schedule": None,
                    "missing_information": False,
                    "unverified": True,
                }
            )
            continue
        existing = list(schedules_by_device.get(dev_ref, ()))
        if not existing:
            items.append(
                {
                    "device_ref": dev_ref,
                    "device_name": dev_name,
                    "title": f"Bảo dưỡng định kỳ {dev_name}",
                    "proposed_due_on": None,
                    "cadence_months": None,
                    "priority": "MEDIUM",
                    "reason": "Chưa có lịch bảo dưỡng hoặc chính sách chu kỳ xác thực; cần bạn chọn ngày và chu kỳ.",
                    "has_existing_schedule": False,
                    "missing_information": True,
                }
            )
            continue

        for sched in existing:
            raw_due = sched.get("dueOn")
            cadence = sched.get("cadenceMonths")
            title = str(sched.get("title") or f"Bảo dưỡng {dev_name}")
            status = str(sched.get("status") or "SCHEDULED").upper()
            if status in {"COMPLETED", "CANCELLED"}:
                continue
            due: date | None = None
            if isinstance(raw_due, str) and raw_due.strip():
                try:
                    due = date.fromisoformat(raw_due.strip()[:10])
                except ValueError:
                    due = None
            if due is None:
                continue
            if due > horizon_end:
                continue
            days_until = (due - today).days
            if days_until < 0:
                priority = "HIGH"
                reason = f"Đã quá hạn {abs(days_until)} ngày."
            elif days_until <= 30:
                priority = "MEDIUM"
                reason = f"Sắp đến hạn trong {days_until} ngày."
            else:
                priority = "LOW"
                reason = f"Trong kế hoạch {horizon_months} tháng tới."
            items.append(
                {
                    "device_ref": dev_ref,
                    "device_name": dev_name,
                    "schedule_ref": sched.get("ref"),
                    "title": title,
                    "proposed_due_on": due.isoformat(),
                    "cadence_months": cadence if isinstance(cadence, int) else None,
                    "priority": priority,
                    "reason": (
                        f"{reason} (Danh sách lịch có thể chưa đầy đủ do giới hạn trang.)"
                        if dev_ref in incomp
                        else reason
                    ),
                    "has_existing_schedule": True,
                    "missing_information": False,
                    "unverified": False,
                }
            )

    priority_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "UNVERIFIED": 3}
    items.sort(
        key=lambda x: (
            priority_rank.get(str(x["priority"]), 9),
            str(x.get("proposed_due_on") or "9999-12-31"),
            str(x.get("device_name") or ""),
        )
    )
    return items
