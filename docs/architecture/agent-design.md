# Agent Design & Production Architecture (`multi_agent_1x3`)

> **Status:** Active (V2 Hybrid) — Source of truth: `src/homecare_ai/agents/{runtime,outputs,context,maintenance_planner,streaming_reply}.py`.
> *Supersedes earlier `B`/`C`/`D` experimental condition documents.*

## 1. Fixed Production Runtime (`multi_agent_1x3`)

A single Pydantic AI runtime factory (`build_agent`) runs a fixed **1 Orchestrator + 3 Specialist Agents** architecture (`ARCHITECTURE_ID = "multi_agent_1x3"`). There is no user-facing mode selector and no `AI_CONDITION` flag. All agents share the same model, settings, `ReplyPlan` output schema, deterministic renderer, `ReferenceRegistry`, and task-wide `UsageLimits` ledger (`AGENT_REQUEST_LIMIT`, `AGENT_TOTAL_TOKEN_LIMIT`, `AGENT_TOOL_CALL_LIMIT`).

| Role | Agent Name | Toolset / Tools | Responsibility |
|---|---|---|---|
| **Orchestrator** | `homecare_orchestrator` | `all_reads` (21 tools) + 3 delegation tools | Simple lookups directly; delegates complex, visual, or planning tasks to the matching specialist. |
| **Specialist 1** | `diagnostic_agent` | None (receives symptoms + validated `BinaryContent` image directly via `delegate_diagnostic`) | Multimodal visual & symptom diagnosis, hazard detection (`safety_status`), uncertainty without invented scores. |
| **Specialist 2** | `maintenance_planning_agent` | `device_reads` (5 tools) + `plan_multi_device_maintenance` | Owned devices, warranties, care history, and deterministic multi-device maintenance planning (`build_multi_device_plan`). |
| **Specialist 3** | `service_lifecycle_agent` | `service_lifecycle_reads` (16 tools) | Services, eligible providers, comparison, spare parts, compatibility, requests, quotations, bookings, payments, reviews, orders, returns. |

Specialists return a typed `WorkerResult` (`status`, `summary_vi`, `evidence_refs`, `unmet_fields`, `uncertainty`, `recommended_next_step`, `safety_status`) validated against `ctx.deps.evidence`. Specialists cannot delegate further or mutate state.

## 2. Multimodal Image Handling & Idempotency

- **Validation (`conversation/service.py`):** Accepts optional `image_base64` (<= 5 MB decoded) and `image_mime_type` (`image/jpeg`, `image/png`, `image/webp`). Verifies Base64, magic bytes, structural headers (PNG `IHDR`/`IDAT`/`IEND`, JPEG SOF+EOI, WEBP `VP8`/`VP8L`/`VP8X`), dimensions (`<= 8192px`), and total pixels (`<= 25M`).
- **Direct delegation:** Validated `(bytes, mime)` is held transiently in `HomeCareContext.image_content` for the active turn, passed directly as `BinaryContent` to `diagnostic_agent` by `delegate_diagnostic`, and cleared in `finally`.
- **Fingerprint & privacy:** `turn_fingerprint` includes the decoded image SHA-256 and verified MIME type so reusing `message_id` with a different image returns a conflict (`409`). Raw image bytes are never stored in PostgreSQL, Redis, RabbitMQ, logs, or telemetry; serialized `message_history` strips any binary/image parts into a safe text placeholder so follow-up turns retain context.

## 3. Structured Output & Grounded Renderer

The Orchestrator never emits free-form customer prose directly. It outputs a strict `ReplyPlan` (`extra="forbid"`):
- `kind`: `answer` | `clarification` | `selection` | `safety_escalation` | `no_match` | `abstention` | `unavailable`
- `evidence_refs`: list of 0–4 verified run evidence refs
- `requested_field` / `requested_fields`: clarification field names (`device`, `symptoms`, `service`, `provider`, `saved_address`, `preferred_window`, `booking`, `request`)
- `presentation_intent`: optional `summary` | `comparison` | `recommendation` | `clarification` | `status` | `next_step`
- `proposed_action`: optional `ProposedMaintenanceAction` for confirmed in-chat Android actions
- `diagnostic_assessment`: optional `DiagnosticAssessment` rendered as `diagnostic_card`

An `@agent.output_validator` invokes `render_reply(output, ctx.deps.evidence)` and raises `ModelRetry` on invalid references or contract violations. Multi-device plans recorded under operation `"maintenance_plan"` are rendered deterministically in Vietnamese and mapped to `maintenance_plan` UI blocks in `outputs.py`.

### Deterministic Grounding Rules (`outputs.py`)

- **Fail-closed downgrades:** All `UNAVAILABLE`/`REAUTH_REQUIRED` → `unavailable`; all `NEED_INPUT` → `saved_address` clarification; all `EMPTY` → `no_match`.
- **Safety escalation:** `safety_escalation` returns a fixed Vietnamese electrical/fire safety instruction advising the user to avoid contact and seek a technician.
- **Formatting & preservation:**
  - Currency formatted as Vietnamese VND (`150.000 đ`); ratings formatted as `4,8/5 (120 đánh giá)`.
  - Service rows preserve `inspectionFeePolicy` and `inspectionFeeWarning` when present.
  - Warranty sections always append: *"Hồ sơ bảo hành không đồng nghĩa yêu cầu bảo hành đã được chấp nhận."*
  - UI blocks preserve explicit `0` amounts (no falsy `or` fallbacks).
  - JWT verification (`auth.py`) allows `leeway=60` seconds for `iat` clock skew while strictly enforcing `exp > now`.
