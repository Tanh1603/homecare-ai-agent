"""Regression tests for deterministic item-ref -> top-level evidence_ref normalization."""

from homecare_ai.agents.outputs import ReplyPlan, render_reply
from homecare_ai.agents.runtime import normalize_evidence_refs, normalize_reply_plan
from homecare_ai.tools.evidence import ReadResult, ReadStatus


def _sample_evidence() -> dict[str, ReadResult]:
    return {
        "top_ev_1": ReadResult(
            status=ReadStatus.OK,
            operation="search_services",
            items=(
                {
                    "ref": "item_ref_ac_1",
                    "providerRef": "prov_ref_1",
                    "name": "Vệ sinh máy lạnh",
                },
                {
                    "ref": "item_ref_ac_2",
                    "providerRef": "prov_ref_1",
                    "name": "Bảo dưỡng máy lạnh",
                },
            ),
            page=1,
            total_pages=1,
            trace_id="trace-1",
        )
    }


def test_top_level_ref_passes_through_unchanged() -> None:
    ev = _sample_evidence()
    assert normalize_evidence_refs(["top_ev_1"], ev) == ["top_ev_1"]


def test_item_level_ref_resolves_to_parent_evidence_ref_and_deduplicates() -> None:
    ev = _sample_evidence()
    result = normalize_evidence_refs(["item_ref_ac_1", "item_ref_ac_2"], ev)
    assert result == ["top_ev_1"]


def test_provider_ref_resolves_to_parent_evidence_ref() -> None:
    ev = _sample_evidence()
    assert normalize_evidence_refs(["prov_ref_1"], ev) == ["top_ev_1"]


def test_unknown_or_fabricated_ref_is_not_rewritten() -> None:
    ev = _sample_evidence()
    assert normalize_evidence_refs(["fabricated_ref"], ev) == ["fabricated_ref"]


def test_normalize_reply_plan_clears_stray_requested_fields_on_answer() -> None:
    ev = {
        "ev_services": ReadResult(
            status=ReadStatus.OK,
            operation="services",
            items=(
                {
                    "ref": "svc_1",
                    "name": "Sửa tủ lạnh Samsung",
                    "priceType": "QUOTE_REQUIRED",
                },
            ),
            page=1,
            total_pages=1,
            trace_id="trace-2",
        )
    }
    plan = ReplyPlan(
        kind="answer",
        evidence_refs=["ev_services"],
        requested_field="preferred_window",
        requested_fields=["preferred_window"],
    )
    repaired = normalize_reply_plan(plan, ev)
    assert repaired.kind == "answer"
    assert repaired.requested_field is None
    assert repaired.requested_fields == []
    reply = render_reply(repaired, ev)
    assert reply.kind == "answer"


def test_clarification_with_ok_evidence_is_preserved_not_promoted_to_answer() -> None:
    """AI13 & AI14: when customer has multiple matching devices and model asks clarification,
    never promote clarification to answer just because a tool returned OK."""
    ev = {
        "ev_devices": ReadResult(
            status=ReadStatus.OK,
            operation="devices",
            items=(
                {
                    "ref": "dev_1",
                    "name": "Máy lạnh Daikin Phòng 1",
                    "deviceType": "AC",
                },
                {
                    "ref": "dev_2",
                    "name": "Máy lạnh LG Phòng 2",
                    "deviceType": "AC",
                },
            ),
            page=1,
            total_pages=1,
            trace_id="trace-3",
        )
    }
    plan = ReplyPlan(
        kind="clarification",
        evidence_refs=["ev_devices"],
        requested_field="device",
    )
    repaired = normalize_reply_plan(plan, ev)
    assert repaired.kind == "clarification"
    assert repaired.evidence_refs == []
    assert repaired.requested_field == "device"
    reply = render_reply(repaired, ev)
    assert reply.kind == "clarification"
    assert reply.requested_fields == ["device"]


def test_invalid_evidence_refs_do_not_attach_unrelated_ok_evidence() -> None:
    """AI23: invalid/fabricated evidence_refs must NOT be replaced with every OK evidence."""
    ev = {
        "ev_devices": ReadResult(
            status=ReadStatus.OK,
            operation="devices",
            items=({"ref": "dev_1", "name": "Tủ lạnh Samsung"},),
            page=1,
            total_pages=1,
            trace_id="trace-4",
        ),
        "ev_bookings": ReadResult(
            status=ReadStatus.OK,
            operation="bookings",
            items=({"ref": "bk_1", "serviceName": "Vệ sinh máy lạnh"},),
            page=1,
            total_pages=1,
            trace_id="trace-5",
        ),
    }
    plan = ReplyPlan(
        kind="answer",
        evidence_refs=["fabricated_ref_999"],
    )
    repaired = normalize_reply_plan(plan, ev)
    assert repaired.evidence_refs == ["fabricated_ref_999"]
    # render_reply must reject the invalid ref rather than leaking unrelated OK evidence
    import pytest

    with pytest.raises(ValueError, match="Invalid evidence references"):
        render_reply(repaired, ev)


def test_empty_evidence_refs_with_multiple_ok_results_does_not_attach_all_unrelated() -> (
    None
):
    """AI14 & AI23: when multiple OK tools ran and answer omitted evidence_refs, do not attach all."""
    ev = {
        "ev_devices": ReadResult(
            status=ReadStatus.OK,
            operation="devices",
            items=({"ref": "dev_1", "name": "Tủ lạnh Samsung"},),
            page=1,
            total_pages=1,
            trace_id="trace-6",
        ),
        "ev_orders": ReadResult(
            status=ReadStatus.OK,
            operation="orders",
            items=({"ref": "ord_1", "merchantName": "Shop A"},),
            page=1,
            total_pages=1,
            trace_id="trace-7",
        ),
    }
    plan = ReplyPlan(kind="answer", evidence_refs=[])
    repaired = normalize_reply_plan(plan, ev)
    assert repaired.evidence_refs == []
