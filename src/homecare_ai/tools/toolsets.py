"""Reusable native Pydantic AI toolsets for HomeCare read-only capabilities."""

from pydantic_ai import FunctionToolset

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.tools.booking import BOOKING_TOOLS
from homecare_ai.tools.commerce import COMMERCE_TOOLS
from homecare_ai.tools.household import DEVICE_TOOLS
from homecare_ai.tools.provider import PROVIDER_TOOLS
from homecare_ai.tools.review import REVIEW_TOOLS


def build_toolsets() -> dict[str, FunctionToolset[HomeCareContext]]:
    """Build the shared Orchestrator registry and constrained specialist registries."""
    device_reads = FunctionToolset(
        DEVICE_TOOLS, id="homecare-device-reads", sequential=True
    )
    service_lifecycle_reads = FunctionToolset(
        [*PROVIDER_TOOLS, *BOOKING_TOOLS, *REVIEW_TOOLS, *COMMERCE_TOOLS],
        id="homecare-service-lifecycle-reads",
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
        "service_lifecycle_reads": service_lifecycle_reads,
    }
