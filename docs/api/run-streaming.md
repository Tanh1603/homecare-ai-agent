# HomeCare AI REST, SSE & Study Telemetry Contract

> **Status:** Active (V2) — Source of truth: `src/homecare_ai/conversation/{api,schemas,service}.py`, `src/homecare_ai/agents/outputs.py`, `src/homecare_ai/worker.py`.

Backend HTTP/SSE contract consumed by the Android Customer AI Assistant (`homecare-mobile`) through Spring Cloud Gateway.

## 1. Authentication, Ownership & Error Codes

All `/api/v1/ai/*` endpoints require:
- `Authorization: Bearer <Supabase customer JWT>`
- `X-Internal-Gateway-Secret` (injected by Spring Cloud Gateway; never supplied by clients)

Organization-scoped requests (`X-Organization-Id`) are rejected. Every conversation, message history, run, stream, and cancel request verifies conversation ownership in PostgreSQL before reading Redis.

| HTTP Status | Meaning |
|---|---|
| `401` | Missing, expired, or invalid Bearer JWT |
| `403` | Missing/invalid gateway secret, unauthorized role, or `X-Organization-Id` present |
| `404` | Conversation or run does not exist or is not owned by the caller |
| `409` | Stale `expected_version`, busy conversation, or `message_id` reused with a different payload |
| `422` | Schema validation error (e.g., malformed `Last-Event-ID`, missing `address_id`, non-allowlisted telemetry metadata key) |
| `503` | Required auth config, Gateway, database, or Redis stream unavailable |

## 2. REST Endpoints (`/api/v1/ai`)

All JSON responses are wrapped in `ApiEnvelope`:

```json
{
  "success": true,
  "code": 202,
  "message": "Run accepted",
  "data": { "...": "..." },
  "timestamp": "2026-12-17T05:00:00Z",
  "traceId": "00000000-0000-0000-0000-000000000001"
}
```

| Method & Path | Request | Success |
|---|---|---|
| `POST /conversations` | Empty body | `201` — `ConversationView` |
| `GET /conversations` | Query `limit` (1–50, default 20) | `200` — `list[ConversationView]` with `preview`, `active_run_id` |
| `GET /conversations/{id}` | None | `200` — `ConversationView` |
| `GET /conversations/{id}/messages` | Query `limit` (1–100), optional `before_version` | `200` — `ConversationMessagesView` (`items`, `has_more`, `active_run_id`) |
| `POST /conversations/{id}/runs` | `TurnInput` | `202` — `TurnView` (`status: "QUEUED"`) |
| `GET /conversations/{id}/runs/{run_id}` | None | `200` — durable `TurnView` from PostgreSQL |
| `GET /conversations/{id}/runs/{run_id}/stream` | Optional header `Last-Event-ID` | `200 text/event-stream` |
| `POST /conversations/{id}/runs/{run_id}/cancel` | Empty body | `200` — `TurnView` (cooperative cancellation) |
| `POST /conversations/{id}/messages` | `TurnInput` | `200` — synchronous `TurnView` (legacy/fallback) |
| `POST /telemetry/events` | `StudyTelemetryBatchInput` (1–50 events) | `202` — `{"accepted": 2}` |

### Example: `POST /conversations/{id}/runs`

```json
{
  "message_id": "11111111-1111-4111-8111-111111111111",
  "expected_version": 0,
  "message": "Tìm dịch vụ vệ sinh máy lạnh",
  "turn_type": "text"
}
```

For `saved_address` selection (Android sends a fixed non-PII message; backend passes `"[selection:saved_address]"` to the LLM and resolves province/ward server-side via `_resolve_confirmed_area()`):

```json
{
  "message_id": "22222222-2222-4222-8222-222222222222",
  "expected_version": 1,
  "message": "Đã chọn địa chỉ đã lưu",
  "turn_type": "selection",
  "selection_kind": "saved_address",
  "address_id": "33333333-3333-4333-8333-333333333333"
}
```

## 3. SSE Wire Format & Direct Verified Streaming

```text
id: 1733600000000-0
event: status
data: {"status":"RUNNING"}

id: 1733600000100-0
event: delta
data: {"text":"Mình tìm thấy "}

id: 1733600000160-0
event: done
data: {"status":"COMPLETED","run_id":"44444444-4444-4444-8444-444444444444","version":1,"reply_kind":"answer","requested_fields":[],"ui_blocks":[{"type":"service_card","title":"Vệ sinh máy lạnh","price_type":"FIXED","price_vnd":150000}]}
```

- **Terminal events:** `done` (`COMPLETED`), `error` (`FAILED`), `cancelled` (`CANCELLED`). Heartbeats are SSE comments (`: keepalive`).
- **Direct streaming (V2):** `worker.py` streams the pre-rendered `source_text` directly via `stream_direct_verified_reply()` on word/newline boundaries — **no second LLM copy-writer call** and no artificial sleep. Every delta is prefix-verified against `source_text` and checked against `cancel_requested`.
- **Reconnection:** Clients append only new `delta` frames, store the latest Redis Stream ID, and reconnect with `Last-Event-ID`. If the stream expired, the server emits a terminal snapshot without an `id` whose `reply` **replaces** accumulated text. Always reconcile uncertain terminal states via `GET /runs/{run_id}`.

## 4. Validated Native UI Blocks (`ui_blocks`)

All UI blocks are deterministically built from verified tool evidence (or authenticated owner addresses for `saved_address_choice`). VND is formatted in text as `150.000 đ` and carried as integer `price_vnd` in JSON. Explicit `0` prices (e.g., `totalDueAfterCredit == 0` or `quotedPrice == 0`) are preserved without falsy fallbacks.

| `type` | Purpose | Key Fields & Safety Rules |
|---|---|---|
| `device_choice` | Pick an owned appliance | `selection_ref`, `resource_id`, `title`, `subtitle` (`brand · model · type`), `status` |
| `saved_address_choice` | Pick a saved service address in chat | `resource_id` (address UUID), `title`, `subtitle` (`ward, province` only — no street/phone), `status` (`DEFAULT`) |
| `service_card` | Recommend a service offering | `resource_id`, `provider_id`, `title`, `subtitle` (provider), `price_type`, `price_vnd`, `inspection_fee`, `duration_minutes`, `rating_avg`, `review_count` |
| `product_card` | Recommend a product/spare part | `resource_id`, `title`, `subtitle` (merchant), `price_vnd`, `available_qty`, `installable`, `rating_avg`, `review_count` |
| `warranty_card` | Show warranty record summary | `title`, `subtitle` (issuer), `status`, `ends_on` (does not imply claim approval) |
| `maintenance_card` | Show maintenance schedule | `title`, `due_on`, `cadence_months`, `status` |
| `booking_card` | Show booking status | `selection_ref`, `resource_id`, `title`, `subtitle` (provider), `status`, `price_vnd` (explicit `is not None` check for `quotedPrice`), `scheduled_start` |
| `order_card` | Show commerce order summary | `selection_ref`, `resource_id`, `title` (merchant), `subtitle` (`method · paymentStatus`), `status`, `price_vnd`. **Fail-closed** if `resource_id` cannot be resolved for `actor_id`. |
| `quotation_card` | Show quotation / revised quotation | `selection_ref`, `resource_id`, `title`, `subtitle`, `status`, `price_vnd` (`totalDueAfterCredit` only, preserves `0`). **Fail-closed** if `resource_id` cannot be resolved for `actor_id`. |
| `maintenance_action` | **In-chat Action** confirmation card | `action` (`set_maintenance_reminder` \| `create_maintenance_schedule`), `resource_id` (schedule UUID), `device_id`, `device_label`, `current_enabled`, `desired_enabled`, `cadence_months`, `due_on`, `reminder_lead_time_days`, `requires_confirmation: true`. **Never auto-executed**; Android invokes existing Java API only after explicit tap, using `Idempotency-Key` for schedule creation. |

### Contextual Handoff (Android)

- Selecting `device_choice` updates `confirmedDeviceId` in `AiChatViewModel` **only after** `POST /runs` returns success (and preserves `pendingConfirmedDeviceId` across network-error retries).
- Tapping **"Đặt lịch ngay"** on `service_card` navigates to Android's native booking screen with `serviceId`, `preferredProviderId`, and `deviceId`. The native screen re-validates pricing, slots, and eligibility directly against Java backend APIs.

## 5. Study Telemetry (`POST /api/v1/ai/telemetry/events`)

Persists owner-scoped Phase 08 usability study events into `ai_study_telemetry_events` (migration `0004_study_telemetry_events`). `study_condition` (`MANUAL` | `AI_ASSISTED`) is strictly separate from server runtime `AI_CONDITION` (`B` | `C` | `D`).

```json
{
  "events": [
    {
      "event_type": "ai_response_completed",
      "study_condition": "AI_ASSISTED",
      "study_session_id": "sess-001",
      "task_code": "T1_BOOK_AC_CLEAN",
      "screen_name": "AiAssistantScreen",
      "run_id": "44444444-4444-4444-8444-444444444444",
      "duration_ms": 4200,
      "success": true,
      "client_timestamp_ms": 1797400000000,
      "metadata": {
        "response_kind": "answer",
        "ui_block_count": "2"
      }
    }
  ]
}
```

- **Allowed `event_type`:** `task_started`, `screen_viewed`, `user_action`, `ai_message_sent`, `clarification_selected`, `ai_response_completed`, `in_chat_action_confirmed`, `in_chat_action_completed`, `in_chat_action_failed`, `native_handoff_opened`, `native_handoff_returned`, `booking_submitted`, `domain_outcome_verified`, `task_finished`, `task_failed`.
- **Metadata allowlist:** `action_type`, `agent_condition`, `selection_kind`, `response_kind`, `ui_block_count`, `card_type`, `source_screen`, `target_screen`, `handoff_target`, `error_category`, `retry_count`. Any other key (including `reply_kind`, `customer_phone`, `token`, `prompt`) returns `422`.
- **Completion & dedup:** Android emits `ai_response_completed` on both SSE `done` and REST reconciliation (`applyAuthoritativeRun`), deduplicated per `run_id` within `AiChatViewModel`.
- **Known limitations:** Metadata values are bounded strings/primitives (max 120 chars) rather than per-key enums; Android sends telemetry fire-and-forget, so offline events may be dropped.
