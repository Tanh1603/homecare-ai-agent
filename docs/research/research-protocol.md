# Research Protocol (V2 — Read-Only + Native UI Handoff)

> **Status:** Active (V2) — Rebaselined for the implemented HomeCare AI Architecture V2 (read-only tools + deterministic Vietnamese renderer + contextual Android native handoff). Autonomous Java `ActionProposal` write execution is **deferred** and out of scope for this protocol.

## 1. Research Question

How does integrating a domain-grounded AI Agent (read-only tools + contextual native UI handoff) into a household appliance management and care application affect **task effectiveness**, **interaction efficiency**, and **user satisfaction** (ISO 9241-11:2018) compared to traditional manual app usage?

## 2. Two-Study Evaluation Design

### Study A — Automated AI Architecture Comparison (`B` vs `C` vs `D`)

Compares internal server-configured runtime topologies (`AI_CONDITION`) on identical held-out Vietnamese scenarios against an isolated HomeCare backend, sharing the same LLM provider/model/settings, 21 read-only tools, `ReplyPlan` schema, deterministic renderer, and task usage ledger:

| Condition | Runtime Topology | Primary Difference |
|---|---|---|
| **`B`** | Single Primary Agent (`primary_single`) | Direct access to all 21 read-only tools. |
| **`C`** | Orchestrator + Generalist Workers (`primary_workflow`) | Optional delegation to 4 workers with shared generalist instructions. |
| **`D`** | Orchestrator + Role-Specialized Workers (`primary_workflow`) | Identical to `C` except worker role instructions (`device`, `triage`, `service`, `lifecycle`). |

### Study B — Human Usability Study (`MANUAL` vs `AI_ASSISTED`)

Within-subject comparison on the same Android Customer app and isolated HomeCare backend:

| Study Arm | Telemetry `study_condition` | Metadata `agent_condition` | User Flow |
|---|---|---|---|
| **A (Manual)** | `MANUAL` | *(omitted)* | Traditional Android screens directly calling Java APIs via Gateway. |
| **B (AI Single Agent)** | `AI_ASSISTED` | `B` | AI Assistant screen → verified cards → native Android handoff (e.g., booking create) → user confirms in native UI. |
| **D (AI Specialized Multi-Agent)** | `AI_ASSISTED` | `D` | Same UI and native handoff; backend configured with `AI_CONDITION=D`. |

> **Critical separation:** `study_condition` (`MANUAL` | `AI_ASSISTED`) records the usability-study arm; `agent_condition` (`B` | `D`) distinguishes the two AI-assisted arms in `ai_study_telemetry_events.event_meta` and the study manifest.

## 3. Instrumentation & Ground-Truth Linkage

1. **Telemetry (`POST /api/v1/ai/telemetry/events`):**
   - Both `MANUAL` and `AI_ASSISTED` sessions emit owner-scoped, privacy-safe events (`task_started`, `screen_viewed`, `user_action`, `ai_message_sent`, `clarification_selected`, `ai_response_completed`, `native_handoff_opened`, `booking_submitted`, `domain_outcome_verified`, `task_finished`, `task_failed`).
   - Only allowlisted metadata keys are accepted (`agent_condition`, `selection_kind`, `response_kind`, `ui_block_count`, `card_type`, `source_screen`, `target_screen`, `handoff_target`, `error_category`, `retry_count`). No raw prompts, replies, phone numbers, street addresses, or JWTs are stored in telemetry.
2. **Authoritative Outcome Verification:**
   - Because AI performs **no autonomous writes**, task success for write tasks (e.g., booking creation) is verified by linking the Android `booking_submitted` event (via `study_session_id`, `task_code`, `owner_id`, and timestamp) to the authoritative persisted Java record (e.g., `bookings` table / API read-back).
   - For read-only/lookup tasks (e.g., warranty check, part compatibility, COD order status), success is scored against the deterministic fixture ground truth and transcript evidence.

## 4. Controls, Counterbalancing & Ethics

- Use synthetic participant accounts and isolated DEV/TEST fixtures; never collect real customer PII or real payments.
- Counterbalance condition order across participants and rotate equivalent task variants to mitigate learning effects.
- Verify **Manual independence**: include at least one check confirming Manual flows remain usable when the AI API/LLM is offline.
- Account for fire-and-forget telemetry loss by flagging sessions with missing `task_started` or `task_finished` markers during analysis.
