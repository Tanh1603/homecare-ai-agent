# Agent Design & Experimental Conditions (V2)

> **Status:** Active (V2) — Source of truth: `src/homecare_ai/agents/{runtime,outputs,context,streaming_reply}.py`.

## 1. Shared Runtime (`B`, `C`, `D`)

A single Pydantic AI runtime factory (`build_agent`) serves three server-configured experimental conditions (`AI_CONDITION`). All three share the exact same model, settings, 21 read-only tools, `ReplyPlan` output schema, deterministic renderer, `ReferenceRegistry`, and task-wide `UsageLimits` ledger (`AGENT_REQUEST_LIMIT`, `AGENT_TOTAL_TOKEN_LIMIT`, `AGENT_TOOL_CALL_LIMIT`).

| Condition | Agent Name | Behavior |
|---|---|---|
| **`B`** *(default)* | `primary_single` | Strong Single Primary Agent calling any of the 21 `all_reads` tools directly. |
| **`C`** | `primary_workflow` | Orchestrator that may call `all_reads` directly or delegate to 4 optional read-only workers, all using the identical `GENERALIST` instruction text. |
| **`D`** | `primary_workflow` | Identical to `C` in topology, delegation names, tool grants, schemas, and budgets; differs **only** in specialized worker role instructions. |

### Optional Read-Only Workers (`C` and `D` only)

| Delegation Tool | Worker Name | Toolset Grant | Role in `D` |
|---|---|---|---|
| `device_context` | `device_worker` | `device_reads` (5 tools) | Device identity, care history, warranty, maintenance schedules |
| `symptom_triage` | `triage_worker` | None (context only) | Symptom urgency and electrical/fire hazard escalation |
| `service_options` | `service_worker` | `service_reads` (2 tools) | Service catalog search and confirmed-area provider eligibility |
| `lifecycle_context` | `lifecycle_worker` | `lifecycle_reads` (14 tools) | Requests, quotations, bookings, payments, reviews, commerce orders/returns |

Workers return a typed `WorkerResult` (`status`, `summary_vi`, `evidence_refs`, `unmet_fields`, `uncertainty`) validated against `ctx.deps.evidence`. Workers cannot delegate further or mutate state.

## 2. Structured Output & Grounded Renderer

The primary agent never emits free-form customer prose directly. It outputs a strict `ReplyPlan` (`extra="forbid"`):
- `kind`: `answer` | `clarification` | `selection` | `safety_escalation` | `no_match` | `abstention` | `unavailable`
- `evidence_refs`: list of 0–4 verified run evidence refs
- `requested_field` / `requested_fields`: clarification field names (`device`, `symptoms`, `service`, `provider`, `saved_address`, `preferred_window`, `booking`, `request`)
- `presentation_intent`: optional `summary` | `comparison` | `recommendation` | `clarification` | `status` | `next_step`

An `@agent.output_validator` invokes `render_reply(output, ctx.deps.evidence)` and raises `ModelRetry` on invalid references or contract violations.

### Deterministic Grounding Rules (`outputs.py`)

- **Fail-closed downgrades:** All `UNAVAILABLE`/`REAUTH_REQUIRED` → `unavailable`; all `NEED_INPUT` → `saved_address` clarification; all `EMPTY` → `no_match`.
- **Safety escalation:** `safety_escalation` returns a fixed Vietnamese electrical/fire safety instruction advising the user to avoid contact and seek a technician.
- **Formatting & preservation:**
  - Currency formatted as Vietnamese VND (`150.000 đ`); ratings formatted as `4,8/5 (120 đánh giá)`.
  - Service rows preserve `inspectionFeePolicy` and `inspectionFeeWarning` when present.
  - Warranty sections always append: *"Hồ sơ bảo hành không đồng nghĩa yêu cầu bảo hành đã được chấp nhận."*
  - UI blocks preserve explicit `0` amounts (no falsy `or` fallbacks).
