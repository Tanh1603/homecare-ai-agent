"""Unit tests for ISS-003 (maintenance planning delegation) and ISS-004 (429 retry)."""

import pytest
from pydantic_ai.exceptions import ModelHTTPError

from homecare_ai.agents.runtime import ORCHESTRATOR, _run_with_429_retry


def test_orchestrator_mandates_maintenance_planning_delegation() -> None:
    assert "delegate_maintenance_planning" in ORCHESTRATOR
    assert "ALWAYS delegate" in ORCHESTRATOR
    assert "3, 6, or 12 months" in ORCHESTRATOR
    assert "maintenance_plan" in ORCHESTRATOR


@pytest.mark.asyncio
async def test_run_with_429_retry_recovers_within_budget() -> None:
    attempts = 0

    async def flaky() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise ModelHTTPError(status_code=429, model_name="gemini-test")
        return "ok"

    result = await _run_with_429_retry(flaky, delays=(0.0, 0.0))
    assert result == "ok"
    assert attempts == 3


@pytest.mark.asyncio
async def test_run_with_429_retry_does_not_retry_non_429() -> None:
    attempts = 0

    async def bad_request() -> str:
        nonlocal attempts
        attempts += 1
        raise ModelHTTPError(status_code=400, model_name="gemini-test")

    with pytest.raises(ModelHTTPError) as exc_info:
        await _run_with_429_retry(bad_request, delays=(0.0, 0.0))
    assert exc_info.value.status_code == 400
    assert attempts == 1


@pytest.mark.asyncio
async def test_run_with_429_retry_reraises_after_exhaustion() -> None:
    attempts = 0

    async def always_limited() -> str:
        nonlocal attempts
        attempts += 1
        raise ModelHTTPError(status_code=429, model_name="gemini-test")

    with pytest.raises(ModelHTTPError) as exc_info:
        await _run_with_429_retry(always_limited, delays=(0.0, 0.0))
    assert exc_info.value.status_code == 429
    assert attempts == 3
