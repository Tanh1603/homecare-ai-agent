"""Account Lookup workflow: authenticated self-only reads for orders, bookings, quotations, and returns."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homecare_ai.tools.booking import BOOKING_TOOLS
from homecare_ai.tools.commerce import (
    get_order_details,
    list_my_orders,
    list_order_returns,
)
from homecare_ai.tools.household import check_warranty, get_care_history, get_my_devices
from homecare_ai.tools.review import REVIEW_TOOLS

ACCOUNT_LOOKUP_PROMPT = (
    "You handle authenticated customer self-account lookups: orders, returns, bookings, "
    "service requests, quotations, revised quotations, payment summaries, review eligibility, "
    "owned devices, and warranties. Always distinguish empty records (no open returns/bookings) "
    "from upstream errors, and never fabricate prices, amounts, or warranty claim approvals."
)


def account_lookup_tools() -> list[Callable[..., Any]]:
    return [
        *BOOKING_TOOLS,
        *REVIEW_TOOLS,
        list_my_orders,
        get_order_details,
        list_order_returns,
        get_my_devices,
        check_warranty,
        get_care_history,
    ]
