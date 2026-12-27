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


def test_normalize_reply_plan_promotes_clarification_with_ok_evidence_to_answer() -> None:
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
            trace_id="trace-3",
        )
    }
    plan = ReplyPlan(
        kind="clarification",
        evidence_refs=["ev_services"],
        requested_field="preferred_window",
    )
    repaired = normalize_reply_plan(plan, ev)
    assert repaired.kind == "answer"
    assert repaired.evidence_refs == ["ev_services"]
    assert repaired.requested_field is None
    reply = render_reply(repaired, ev)
    assert reply.kind == "answer"
