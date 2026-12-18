# Research Protocol (Multi-Agent Hybrid — MANUAL vs AI_ASSISTED)

> **Status:** Active — Unified **HomeCare Multi-Agent Hybrid (`multi_agent_1x3`)** architecture (1 `homecare_orchestrator` + 3 specialists: `diagnostic_agent`, `maintenance_planning_agent`, `service_lifecycle_agent`), serving Grounded Answer + Confirmed In-chat Action + Contextual Native UI Handoff. There is **one** formal usability study: `MANUAL` vs `AI_ASSISTED`. Legacy `B`/`C`/`D` runtime variants and multi-study splits (`Study A`/`Study B`) have been removed from active requirements. Autonomous Java write execution remains **disabled**.

## 1. Research Question

How does integrating a domain-grounded **Hybrid AI Agent** (read-only tools, explicit in-chat confirmation for simple maintenance actions, and contextual native UI handoff for complex transactions) into a household appliance management and care application affect **task effectiveness**, **interaction efficiency**, and **user satisfaction** (ISO 9241-11:2018) compared to traditional manual app usage?

## 2. Formal Usability Study Design (`MANUAL` vs `AI_ASSISTED`)

Within-subject comparison on the same Android Customer app and isolated HomeCare DEV backend:

| Study Condition | Runtime Architecture | User Flow |
|---|---|---|
| **`MANUAL`** | *(not used)* | Traditional Android screens directly calling Java APIs via Gateway. |
| **`AI_ASSISTED`** | `multi_agent_1x3` *(Orchestrator + 3 specialists)* | Unified AI Chat → Grounded Answer, Confirmed In-chat Action (`set_maintenance_reminder`, `create_maintenance_schedule`), or Contextual Native Handoff (booking, quotation, order/payment/refund). |

> **Separation of concerns:** `study_condition` (`MANUAL` | `AI_ASSISTED`) is the sole formal experimental factor. Study telemetry is **disabled (inert)** for ordinary users unless explicitly started via `StudySessionRegistry.start(...)` and is automatically cleared on logout/account switch (`TokenSessionManager.clearSession()`).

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
