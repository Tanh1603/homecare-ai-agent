"""Maintenance workflow: device inventory, warranty verification, care history, and multi-device planning."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homecare_ai.tools.household import DEVICE_TOOLS, plan_multi_device_maintenance

MAINTENANCE_PROMPT = (
    "You are the Maintenance Planning Agent. Inspect owned household devices, warranties, "
    "care history, and existing maintenance schedules. For multi-device maintenance plans "
    "(3/6/12-month horizons), call plan_multi_device_maintenance(horizon_months=...) to compute "
    "a deterministic, prioritized plan from verified devices and schedules. "
    "Use search_technical_web only for general manufacturer maintenance documentation with "
    "structured technical fields (never customer PII) and return verified source_id values in "
    "WorkerResult.source_ids. Never invent manufacturer intervals or prices; mark missing info "
    "for clarification."
)


def maintenance_tools() -> list[Callable[..., Any]]:
    return [*DEVICE_TOOLS, plan_multi_device_maintenance]
