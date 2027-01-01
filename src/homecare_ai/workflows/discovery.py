"""Discovery workflow: area-locked service search, pricing filters, and spare parts."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homecare_ai.capabilities.services import find_services_for_customer
from homecare_ai.tools.commerce import check_part_compatibility, search_products
from homecare_ai.tools.household import get_my_devices
from homecare_ai.tools.provider import find_eligible_providers, search_services

DISCOVERY_PROMPT = (
    "You handle service discovery, provider comparison, spare parts, and compatibility checks. "
    "Always pass strict budget/rating constraints (max_price_vnd, min_rating) directly to tools "
    "and NEVER drop them to return over-budget items. "
    "When the user mentions a specific time slot (especially late night / early morning such as 02:00), "
    "explicitly state that live technician slot availability cannot be verified yet and suggest "
    "standard business windows instead of claiming a technician is free."
)


def discovery_tools() -> list[Callable[..., Any]]:
    return [
        find_services_for_customer,
        find_eligible_providers,
        search_services,
        search_products,
        check_part_compatibility,
        get_my_devices,
    ]
