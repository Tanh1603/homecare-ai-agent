"""Reusable native Pydantic AI toolsets for HomeCare read capabilities."""

from pydantic_ai import FunctionToolset

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.tools.booking import BOOKING_TOOLS
from homecare_ai.tools.commerce import COMMERCE_TOOLS
from homecare_ai.tools.household import DEVICE_TOOLS
from homecare_ai.tools.provider import PROVIDER_TOOLS
from homecare_ai.tools.review import REVIEW_TOOLS


def build_toolsets() -> dict[str, FunctionToolset[HomeCareContext]]:
    """Build the shared registry and constrained worker registries."""
    device_reads = FunctionToolset(
        DEVICE_TOOLS, id="homecare-device-reads", sequential=True
    )
    service_reads = FunctionToolset(
        PROVIDER_TOOLS, id="homecare-service-reads", sequential=True
    )
    lifecycle_reads = FunctionToolset(
        [*BOOKING_TOOLS, *REVIEW_TOOLS, *COMMERCE_TOOLS],
        id="homecare-lifecycle-reads",
        sequential=True,
    )
    all_reads = FunctionToolset(
        [
            *DEVICE_TOOLS,
            *PROVIDER_TOOLS,
            *BOOKING_TOOLS,
            *REVIEW_TOOLS,
            *COMMERCE_TOOLS,
        ],
        id="homecare-all-reads",
        sequential=True,
    )
    return {
        "all_reads": all_reads,
        "device_reads": device_reads,
        "service_reads": service_reads,
        "lifecycle_reads": lifecycle_reads,
    }
