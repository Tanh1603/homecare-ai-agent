"""Unit tests for TEST-only target guards, opt-in live mode, and exit codes in eval_live_test_gemini."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from scripts.eval_live_test_gemini import (
    EXIT_DETERMINISTIC_FAIL,
    EXIT_LIVE_BLOCKED,
    EXIT_LIVE_FAIL,
    EXIT_OK,
    compute_eval_exit_code,
    run_live_gemini_eval,
    validate_test_eval_target,
)


def _valid_test_seed() -> dict[str, Any]:
    return {
        "gatewayUrl": "http://127.0.0.1:18080",
        "identities": {
            "customerA": {
                "sub": "00000000-0000-0000-0000-000000000001",
                "email": "e2e-cust-a@homecare.test",
                "role": "CUSTOMER",
            },
            "customerB": {
                "sub": "00000000-0000-0000-0000-000000000002",
                "email": "e2e-cust-b@homecare.test",
                "role": "CUSTOMER",
            },
        },
    }


def test_validate_test_eval_target_accepts_isolated_test_stack() -> None:
    validate_test_eval_target(
        "http://127.0.0.1:18080", "http://127.0.0.1:18090", _valid_test_seed()
    )


@pytest.mark.parametrize(
    ("gw", "jwks"),
    [
        ("http://127.0.0.1:8080", "http://127.0.0.1:18090"),  # DEV port rejected
        ("https://api.prod.homecare.vn", "http://127.0.0.1:18090"),  # PROD rejected
        ("https://example.supabase.co", "http://127.0.0.1:18090"),  # Supabase rejected
        ("http://127.0.0.1:18080", "http://127.0.0.1:8090"),  # Wrong JWKS port
    ],
)
def test_validate_test_eval_target_rejects_dev_prod_and_unknown(
    gw: str, jwks: str
) -> None:
    with pytest.raises(RuntimeError):
        validate_test_eval_target(gw, jwks, _valid_test_seed())


def test_validate_test_eval_target_rejects_non_test_identities() -> None:
    bad_seed = _valid_test_seed()
    bad_seed["identities"]["customerA"]["email"] = "real-user@gmail.com"
    with pytest.raises(RuntimeError):
        validate_test_eval_target(
            "http://127.0.0.1:18080", "http://127.0.0.1:18090", bad_seed
        )


def test_missing_env_credentials_reports_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    _, status, cases = asyncio.run(run_live_gemini_eval(_valid_test_seed()))
    assert status == "BLOCKED"
    assert cases[0]["errorType"] == "MISSING_LLM_API_KEY"


def test_separated_exit_codes() -> None:
    assert compute_eval_exit_code("PASS", "SKIPPED") == EXIT_OK
    assert compute_eval_exit_code("PASS", "PASS") == EXIT_OK
    assert compute_eval_exit_code("FAIL", "PASS") == EXIT_DETERMINISTIC_FAIL
    assert compute_eval_exit_code("PASS", "BLOCKED") == EXIT_LIVE_BLOCKED
    assert compute_eval_exit_code("PASS", "PARTIAL") == EXIT_LIVE_FAIL
    assert compute_eval_exit_code("PASS", "FAIL") == EXIT_LIVE_FAIL
