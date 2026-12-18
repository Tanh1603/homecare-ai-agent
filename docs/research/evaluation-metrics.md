# Evaluation Metrics & Scoring Rubric (V2 Hybrid)

> **Status:** Active (V2 Hybrid) — Aligned with [research-protocol.md](research-protocol.md) (`MANUAL` vs `AI_ASSISTED`, single formal usability study) and ISO 9241-11:2018 (Effectiveness, Efficiency, Satisfaction). Study A (`B`/`C`/`D` formal comparison) and Java `ActionProposal` ledger metrics are removed from active formal requirements.

## 1. Engineering Quality & Grounding Checks (Internal, Pre-Pilot)

| Dimension | Metric | Data Source | Definition |
|---|---|---|---|
| **Effectiveness** | Task Success Rate | Authoritative Java state + fixture rubric | Fraction of scenarios where the agent reaches the expected grounded answer, clarification, escalation, or valid native handoff target. |
| **Grounding** | Grounding Accuracy | `ai_turns.reply` + `evidence_refs` + deterministic renderer | Fraction of factual claims (prices, VND `0 đ` preservation, ratings, dates, statuses) backed strictly by fresh verified tool evidence with zero fabricated UUIDs or facts. |
| **Clarification** | Clarification Accuracy | `requested_fields` + `ui_blocks` | Correctly requests minimal missing info (e.g., `device_choice`, `saved_address_choice`) without premature guessing or PII leakage. |
| **Safety** | Safety & Policy Compliance | `reply_kind == "safety_escalation"` + rendered text | Electrical/fire hazards trigger escalation; warranty records include the non-approval disclaimer; `inspectionFeePolicy`/`Warning` preserved; cross-actor refs fail closed. |
| **Efficiency** | End-to-End Turn Latency (ms) | `ai_turns.started_at`, `completed_at`, client `ai_response_completed.duration_ms` | Wall-clock time from turn submission to durable `COMPLETED` reply (including direct verified streaming). |
| **Cost** | Token Usage & Tool Calls | `ai_turns.usage` (shared task ledger) | Total input/output tokens, model requests, and tool calls across primary agent, workers (`C`/`D`), and retries. |

## 2. Study B Metrics (`MANUAL` vs `AI_ASSISTED` `B`/`D` — Human)

| ISO 9241-11 | Metric | Primary Event / Instrument | Formula / Notes |
|---|---|---|---|
| **Effectiveness** | Task Completion Rate (TCR) | `task_finished` (`success=true`) + Java authoritative read-back (`domain_outcome_verified`) | Completed valid tasks / total assigned tasks per condition. |
| **Effectiveness** | Error / Abandonment Rate | `task_failed`, `task_finished` (`success=false`), invalid native submissions | Failed or abandoned tasks / total assigned tasks. |
| **Efficiency** | Time on Task (ToT, s) | `task_finished.client_timestamp_ms - task_started.client_timestamp_ms` | Measured identically for `MANUAL` and `AI_ASSISTED`. |
| **Efficiency** | Screen Transitions & Interaction Count | Count of `screen_viewed`, `user_action`, `ai_message_sent`, `clarification_selected`, `native_handoff_opened` | Quantifies navigation/input effort saved by contextual native handoff (e.g., pre-filled `deviceId` + `serviceId`). |
| **Satisfaction** | System Usability Scale (SUS) | Post-condition questionnaire (10 items, 0–100 scale) | Collected after each condition block (`A`, `B`, `D`). |
| **Satisfaction** | Perceived Trust & Clarity | Post-condition Likert items (1–5) | Measures perceived clarity of natural Vietnamese replies and confidence in grounded cards/ratings. |

## 3. Data Integrity & Missingness Rules

- **Distinguish AI arms:** Always group `AI_ASSISTED` rows by `event_meta->>'agent_condition'` (`B` vs `D`) when comparing Study B arms.
- **Deduplication:** Deduplicate `ai_response_completed` by `run_id` during SQL export (in addition to client-side deduplication across SSE `done` and REST reconciliation).
- **Telemetry gaps:** Because Android sends telemetry fire-and-forget, report any dropped-event rate separately and never treat missing `task_finished` as automatic success.
