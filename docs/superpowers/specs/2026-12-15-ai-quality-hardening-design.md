# HomeCare AI Quality & UX Hardening — Design Specification & Plan A

**Date:** 2026-12-15  
**Branch:** `feat/ai-quality-ux-hardening` (from `dev` @ `7c91ba4`)  
**Principle:** Ponytail Full Mode — reuse existing FastAPI/Pydantic AI/PostgreSQL/Redis Streams/RabbitMQ stack; zero new frameworks, tables, or microservices.

## 1. Capability Matrix (Baseline `7c91ba4`)

| Area | Status | Evidence / Gap |
|---|---|---|
| Conversation CRUD & async runs (`POST/GET /conversations`, `POST/GET/cancel /runs`, `GET /stream`) | Implemented | `src/homecare_ai/conversation/api.py`, `repository.py`, `worker.py`, `stream.py` |
| B/C/D research conditions & comparability | Implemented | `src/homecare_ai/agents/runtime.py` (`C` and `D` differ only in worker instructions) |
| Actor-bound opaque refs & deterministic `render_reply` | Implemented | `src/homecare_ai/tools/references.py`, `agents/outputs.py` |
| Streaming prefix validation (`stream_verified_reply`) | Implemented | `src/homecare_ai/agents/streaming_reply.py`, `worker.py` |
| Gateway secret + `X-Organization-Id` rejection + Supabase JWT | Implemented | `api.py:_require_actor`, `gateway-service/application.yml` (`ai-service-route`) |
| Conversation message history API | **Missing** | `TurnRow` exists in DB; no `GET /conversations/{id}/messages` endpoint or conversation preview |
| Structured native UI contract (`ui_blocks`) | **Missing** | `TurnView` only returns text + `evidence_refs`; Android needs validated choices/cards with separated `selection_ref` and `resource_id` |
| Rating & review counts in Service/Product tools | **Missing** | `tools/provider.py` and `tools/commerce.py` omit `providerRatingAvg`, `providerReviewCount`, `durationMinutes`, `ratingAvg`, `reviewCount` |
| Java `ActionProposal` / approval-ledger write protocol | **Blocked (Deferred)** | No Java action-proposal/approval-ledger contract exists yet; AI remains read-only + native Android workflow handoff. Scored AI-write experiments remain BLOCKED. |

## 2. Architecture & Contract Changes (Plan A)

### 2.1 Conversation History & Preview (Zero DB migrations)
- Extend `ConversationView` with optional `preview: str | None = None` (first user prompt truncated to 120 chars; deterministic, no extra LLM call) and `active_run_id: UUID | None = None` (latest non-terminal run for active-run recovery).
- Add `GET /api/v1/ai/conversations/{conversation_id}/messages?limit=50&before_version=...` returning owner-scoped `ConversationMessagesView` (`conversation_id`, `version`, `busy`, `active_run_id`, `items: list[MessageTurnView]`, `has_more: bool`).
- Each `MessageTurnView` exposes ONLY client-safe fields: `run_id`, `message_id`, `version`, `prompt`, `reply`, `reply_kind`, `requested_fields`, `ui_blocks`, `status`, `created_at`, `completed_at`. Never exposes `prepared_context`, `message_history`, tokens, or worker state.

### 2.2 Validated Structured UI Contract (`ui_blocks`)
- Closed set of `UiBlock` types built deterministically from verified `ReadResult` items + `ReferenceRegistry` inside `agents/outputs.py`:
  - `device_choice`: `selection_ref`, `resource_id` (UUID), `title`, `subtitle` (`brand · model`), `device_type`, `status`
  - `service_card`: `selection_ref`, `resource_id` (offering UUID), `provider_id` (UUID), `title`, `provider_name`, `category`, `price_type`, `fixed_price_vnd`, `base_price`, `inspection_fee`, `rating_avg`, `review_count`, `duration_minutes`
  - `product_card`: `selection_ref`, `resource_id` (product UUID), `title`, `merchant_name`, `category`, `unit_price`, `available_qty`, `rating_avg`, `review_count`, `installable`
  - `warranty_card`: `resource_id` (device UUID if known), `title`, `status`, `ends_on`, `issuer`, `category`
  - `maintenance_card`: `resource_id` (device UUID if known), `title`, `due_on`, `cadence_months`, `status`
  - `booking_card`: `resource_id` (booking UUID), `title`, `provider_name`, `status`, `scheduled_start`, `quoted_price`
- Security invariant: `resource_id` is resolved ONLY from `ReferenceRegistry.resolve(...)` for the authenticated `actor_id` (never parsed from LLM text). Unknown block types degrade safely to verified text on Android.
- Stored in existing `TurnRow.reply_meta["ui_blocks"]` and emitted in `TurnView.ui_blocks`, `MessageTurnView.ui_blocks`, and terminal SSE `done` event payload.

### 2.3 Grounded Tool Enrichment & Vietnamese Quality
- `tools/provider.py:_offering`: project optional `providerRatingAvg`, `providerReviewCount`, `durationMinutes` from Java DTOs.
- `tools/commerce.py:search_products`: project optional `ratingAvg`, `reviewCount` from Java DTOs.
- `agents/outputs.py`: add Vietnamese labels for new fields (`providerRatingAvg`, `providerReviewCount`, `ratingAvg`, `reviewCount`, `durationMinutes`) and format ratings without fabricating `0` scores when `reviewCount <= 0`.
- `agents/runtime.py`: tighten `COMMON` instructions for Vietnamese without diacritics, follow-up pronouns, and concise natural responses while keeping `C`/`D` worker instruction isolation untouched.

## 3. Plan A Tasks
1. **Task A1:** Add failing tests for `GET /conversations/{id}/messages`, `ConversationView.preview` / `active_run_id`, and cross-owner 404 isolation.
2. **Task A2:** Implement `ConversationStore.list_turns`, `list_by_owner` preview/active_run metadata, `ConversationService.list_messages`, and `GET /conversations/{id}/messages`.
3. **Task A3:** Add `UiBlock` schema + deterministic `build_ui_blocks(...)` from verified `ReadResult` + `ReferenceRegistry`, persist in `reply_meta`, and expose on `TurnView` + SSE `done` event.
4. **Task A4:** Enrich `tools/provider.py` and `tools/commerce.py` with optional rating/review/duration fields + Vietnamese `outputs.py` formatting & `runtime.py` Vietnamese clarity.
5. **Task A5:** Run targeted `pytest` + `ruff check` + `ruff format --check` + `pyright`.

## 4. References
- Pydantic AI Agents & Outputs: https://pydantic.dev/docs/ai/core-concepts/agent/ , https://pydantic.dev/docs/ai/core-concepts/output/
- WHATWG Server-Sent Events: https://html.spec.whatwg.org/multipage/server-sent-events.html
- OWASP Top 10 for LLM Applications: https://genai.owasp.org/
