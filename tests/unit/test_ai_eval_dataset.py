"""Deterministic validation harness for the Chapter 5 AI Evaluation Dataset (AI25)."""

from __future__ import annotations

import json
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parents[1] / "eval"
DATASET_PATH = EVAL_DIR / "ai_eval_dataset.json"

REQUIRED_GROUPS = {
    "greeting_and_out_of_scope",
    "clarification_and_ambiguity",
    "text_diagnosis",
    "image_diagnosis",
    "error_codes_and_technical_web_search",
    "cost_and_repair_vs_replace",
    "device_and_history",
    "services_and_multi_condition_search",
    "booking_and_survey",
    "bookings_and_quotations",
    "products_and_spare_parts",
    "orders_and_payment",
    "warranty_and_maintenance",
    "multi_turn_context",
    "safety_and_rbac_isolation",
}


def test_ai_eval_dataset_covers_all_15_groups_with_valid_schema_and_fixtures() -> None:
    data = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    cases = data["cases"]
    assert len(cases) == 27

    seen_ids: set[str] = set()
    seen_groups: set[str] = set()
    total_prompts = 0

    for case in cases:
        cid = case["id"]
        assert cid not in seen_ids, f"Duplicate eval case id: {cid}"
        seen_ids.add(cid)
        seen_groups.add(case["group"])

        mode = case.get("mode")
        assert mode in {"variants", "multi_turn"}, f"Invalid mode in {cid}: {mode}"
        if mode == "variants":
            prompts = case.get("utterances")
            assert "turns" not in case, (
                f"{cid} with mode=variants must not define turns"
            )
            assert isinstance(prompts, list) and len(prompts) >= 2
        else:
            prompts = case.get("turns")
            assert "utterances" not in case, (
                f"{cid} with mode=multi_turn must use turns"
            )
            assert isinstance(prompts, list) and len(prompts) >= 2
        assert all(isinstance(p, str) and p.strip() for p in prompts)
        total_prompts += len(prompts)

        if case.get("requires_image"):
            fixture_rel = case.get("image_fixture")
            assert isinstance(fixture_rel, str) and fixture_rel.strip(), (
                f"Missing image_fixture in {cid}"
            )
            fixture_path = EVAL_DIR / fixture_rel
            assert fixture_path.is_file() and fixture_path.stat().st_size > 0, (
                f"Image fixture missing or empty for {cid}: {fixture_path}"
            )

        assert (
            isinstance(case["expected_capabilities"], list)
            and case["expected_capabilities"]
        )
        assert (
            isinstance(case["forbidden_behavior"], list) and case["forbidden_behavior"]
        )

    missing_groups = REQUIRED_GROUPS - seen_groups
    assert not missing_groups, f"Missing evaluation groups: {missing_groups}"
    assert total_prompts >= 40
