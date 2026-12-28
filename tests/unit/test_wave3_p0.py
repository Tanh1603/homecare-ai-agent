"""Regression tests for Wave 3 P0 (AI15-AI18): multi-condition catalog filters and numbered item memory."""

from __future__ import annotations

from homecare_ai.tools.evidence import ReadResult, ReadStatus
from homecare_ai.tools.provider import filter_catalog_read_result


def test_filter_catalog_enforces_max_price_and_min_rating_strictly() -> None:
    raw = ReadResult(
        ReadStatus.OK,
        "eligible_services",
        items=(
            {
                "name": "Gói A rẻ uy tín",
                "fixedPriceVnd": 250000,
                "inspectionFee": 0,
                "providerRatingAvg": 4.8,
            },
            {
                "name": "Gói B quá đắt",
                "fixedPriceVnd": 450000,
                "inspectionFee": 0,
                "providerRatingAvg": 4.9,
            },
            {
                "name": "Gói C rating thấp",
                "fixedPriceVnd": 200000,
                "inspectionFee": 0,
                "providerRatingAvg": 3.5,
            },
            {
                "name": "Gói D báo giá không có giá cố định",
                "basePrice": None,
                "fixedPriceVnd": None,
                "inspectionFee": 0,
                "providerRatingAvg": 4.7,
            },
        ),
    )
    filtered = filter_catalog_read_result(
        raw,
        max_price_vnd=300000,
        min_rating=4.0,
        price_keys=("fixedPriceVnd", "basePrice"),
    )
    assert filtered.status == ReadStatus.OK
    assert [i["name"] for i in filtered.items] == ["Gói A rẻ uy tín"]

    # Zero-result edge case (e.g. <= 50k) must return EMPTY even when inspectionFee == 0
    zero = filter_catalog_read_result(
        raw, max_price_vnd=50000, price_keys=("fixedPriceVnd", "basePrice")
    )
    assert zero.status == ReadStatus.EMPTY
    assert not zero.items


def test_filter_catalog_returns_empty_when_no_item_meets_strict_constraints() -> None:
    raw = ReadResult(
        ReadStatus.OK,
        "products",
        items=({"name": "Lõi lọc RO", "unitPrice": 550000, "ratingAvg": 4.9},),
    )
    filtered = filter_catalog_read_result(
        raw, max_price_vnd=300000, min_rating=4.0, price_keys=("unitPrice",)
    )
    assert filtered.status == ReadStatus.EMPTY
    assert not filtered.items


def test_build_shown_items_index_numbers_services_for_followup_references() -> None:
    from homecare_ai.agents.outputs import ReplyPlan
    from homecare_ai.agents.runtime import _build_shown_items_index

    plan = ReplyPlan(kind="answer", evidence_refs=["ev-1"])
    evidence = {
        "ev-1": ReadResult(
            ReadStatus.OK,
            "eligible_services",
            items=(
                {"title": "Vệ sinh máy lạnh gói cơ bản"},
                {"title": "Vệ sinh máy lạnh chuyên sâu"},
            ),
        )
    }
    idx = _build_shown_items_index(plan, evidence)
    assert "#1 Vệ sinh máy lạnh gói cơ bản" in idx
    assert "#2 Vệ sinh máy lạnh chuyên sâu" in idx


def test_turn_catalog_filters_stay_sticky_when_second_tool_call_omits_them() -> None:
    from unittest.mock import MagicMock

    from homecare_ai.agents.context import HomeCareContext
    from homecare_ai.tools.references import ReferenceRegistry

    ctx = HomeCareContext(
        clients=MagicMock(),
        refs=ReferenceRegistry(actor_id="cust-1"),
    )
    assert ctx.resolve_turn_catalog_filters(50000, 4.0) == (50000, 4.0)
    # Second tool call in the same turn omits max_price_vnd & min_rating -> sticky constraints still enforced
    assert ctx.resolve_turn_catalog_filters(None, None) == (50000, 4.0)
