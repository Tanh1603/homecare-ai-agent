"""Reproducible evaluation script for the MANUAL vs AI_ASSISTED usability study (Phase 08).

Reads privacy-safe exported telemetry JSON (list of event dicts without PII/prompts/replies/JWTs),
computes per-participant paired metrics (TCR, Time on Task, interaction counts), optional SUS
scores, and reports missingness explicitly. Never fabricates participant findings.

Usage:
    uv run --no-sync python scripts/evaluate_study.py --input study_export.json [--sus sus.json]
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any


def compute_sus(responses: list[int]) -> float:
    """Compute standard System Usability Scale (0-100) from 10 Likert (1-5) items."""
    if len(responses) != 10 or any(not (1 <= r <= 5) for r in responses):
        raise ValueError("SUS requires exactly 10 integer responses in [1, 5]")
    total = 0
    for idx, val in enumerate(responses):
        total += (val - 1) if idx % 2 == 0 else (5 - val)
    return total * 2.5


def summarize_telemetry(
    events: list[dict[str, Any]],
    verified_outcomes: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    outcomes_map = verified_outcomes or {}
    sessions: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for ev in events:
        key = (
            str(ev.get("study_session_id") or ""),
            str(ev.get("task_code") or ""),
            str(ev.get("study_condition") or ""),
        )
        if all(key):
            sessions[key].append(ev)

    by_condition: dict[str, list[dict[str, Any]]] = defaultdict(list)
    conds_per_task: dict[tuple[str, str], set[str]] = defaultdict(set)
    for sess_id, task_code, cond in sessions:
        conds_per_task[(sess_id, task_code)].add(cond)
    incomplete = 0
    for (sess_id, task_code, cond), rows in sessions.items():
        starts = [
            int(r["client_timestamp_ms"])
            for r in rows
            if r.get("event_type") == "task_started"
            and isinstance(r.get("client_timestamp_ms"), int)
        ]
        finishes = [
            r for r in rows if r.get("event_type") in {"task_finished", "task_failed"}
        ]
        if not starts or not finishes:
            incomplete += 1
        end_ts = [
            int(r["client_timestamp_ms"])
            for r in finishes
            if isinstance(r.get("client_timestamp_ms"), int)
        ]
        duration_s = (
            round((max(end_ts) - min(starts)) / 1000.0, 2)
            if starts and end_ts and max(end_ts) >= min(starts)
            else None
        )
        completed = any(
            r.get("event_type") == "task_finished" and r.get("success") is True
            for r in finishes
        )
        outcome_key = f"{sess_id}:{cond}:{task_code}"
        legacy_key = f"{sess_id}:{task_code}"
        matched_entry = outcomes_map.get(outcome_key)
        if (
            matched_entry is None
            and legacy_key in outcomes_map
            and len(conds_per_task[(sess_id, task_code)]) == 1
        ):
            matched_entry = outcomes_map[legacy_key]
        domain_ev_ok = any(
            r.get("event_type") == "domain_outcome_verified"
            and r.get("success") is True
            for r in rows
        )
        if matched_entry is not None:
            raw_verified = matched_entry.get("verified")
            if not isinstance(raw_verified, bool):
                raise ValueError(
                    f"Outcome '{outcome_key}' must provide a strict boolean 'verified' field, got {type(raw_verified).__name__}"
                )
            verified_completed: bool | None = raw_verified
        elif domain_ev_ok:
            verified_completed = True
        else:
            verified_completed = None
        interactions = sum(
            1
            for r in rows
            if r.get("event_type")
            in {
                "screen_viewed",
                "user_action",
                "ai_message_sent",
                "clarification_selected",
                "in_chat_action_confirmed",
                "native_handoff_opened",
            }
        )
        by_condition[cond].append(
            {
                "session_id": sess_id,
                "task_code": task_code,
                "completed": completed,
                "verified_completed": verified_completed,
                "duration_s": duration_s,
                "interactions": interactions,
            }
        )

    summary: dict[str, Any] = {
        "total_task_runs": len(sessions),
        "incomplete_task_runs": incomplete,
        "conditions": {},
    }
    for cond, records in sorted(by_condition.items()):
        n = len(records)
        durs = [r["duration_s"] for r in records if r["duration_s"] is not None]
        ints = [r["interactions"] for r in records]
        reported_completed = sum(1 for r in records if r["completed"])
        verified_rows = [r for r in records if r["verified_completed"] is not None]
        verified_ok = sum(1 for r in verified_rows if r["verified_completed"] is True)
        verified_failed = sum(
            1 for r in verified_rows if r["verified_completed"] is False
        )
        unverified = n - len(verified_rows)
        summary["conditions"][cond] = {
            "n": n,
            "completed": reported_completed,
            "reported_completed": reported_completed,
            "tcr": round(reported_completed / n, 4) if n else None,
            "verified_checked": len(verified_rows),
            "verified_completed": verified_ok,
            "verified_failed": verified_failed,
            "unverified": unverified,
            "verification_coverage": round(len(verified_rows) / n, 4) if n else None,
            "tcr_verified": round(verified_ok / len(verified_rows), 4)
            if verified_rows
            else None,
            "duration_s_median": statistics.median(durs) if durs else None,
            "duration_s_mean": round(statistics.mean(durs), 2) if durs else None,
            "interactions_mean": round(statistics.mean(ints), 2) if ints else None,
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate MANUAL vs AI_ASSISTED study export."
    )
    parser.add_argument(
        "--input", required=True, type=Path, help="Path to telemetry JSON export."
    )
    parser.add_argument(
        "--sus",
        type=Path,
        default=None,
        help="Optional SUS JSON ({participant_id: {MANUAL: [..], AI_ASSISTED: [..]}}).",
    )
    parser.add_argument(
        "--outcomes",
        type=Path,
        default=None,
        help="Optional Java domain-outcome JSON ({'session:task': {'verified': true}}).",
    )
    args = parser.parse_args()

    events = json.loads(args.input.read_text(encoding="utf-8"))
    outcomes = (
        json.loads(args.outcomes.read_text(encoding="utf-8"))
        if args.outcomes is not None
        else None
    )
    report = summarize_telemetry(events, verified_outcomes=outcomes)
    if args.sus is not None:
        sus_raw = json.loads(args.sus.read_text(encoding="utf-8"))
        sus_scores: dict[str, list[float]] = defaultdict(list)
        for cond_map in sus_raw.values():
            for cond, items in cond_map.items():
                sus_scores[cond].append(compute_sus(items))
        report["sus"] = {
            cond: {"n": len(vals), "mean": round(statistics.mean(vals), 2)}
            for cond, vals in sorted(sus_scores.items())
            if vals
        }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
