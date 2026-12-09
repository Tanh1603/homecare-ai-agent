# HomeCare AI run REST and SSE contract

Backend contract for future Web and Android clients. No frontend is implemented in this iteration.

## Authentication and ownership

All endpoints below require `Authorization: Bearer <Supabase customer JWT>` through Spring Cloud Gateway. The Gateway injects its internal origin secret; clients must never set or rely on that secret. Organization-scoped requests are rejected. A run ID is an identifier, not a credential: every status, stream, and cancellation request checks the conversation owner in PostgreSQL before reading Redis. An inaccessible conversation or run returns `404`.

## REST endpoints

The base path is `/api/v1/ai/conversations/{conversation_id}`. JSON responses use the existing HomeCare `ApiEnvelope` with `success`, `code`, `message`, `data`, `timestamp`, and optional `traceId`/`errorCode`.

| Method and path | Request | Success |
|---|---|---|
| `POST /runs` | Existing `TurnInput`: `message_id` UUID, `expected_version`, `message`, and optional address/selection/control fields | `202 Accepted`; `data` contains `run_id`, `message_id`, `version`, `status: "QUEUED"` |
| `GET /runs/{run_id}` | No body | `200`; durable `TurnView`, including status and final reply when completed |
| `POST /runs/{run_id}/cancel` | No body | `200`; current durable `TurnView`; active runs may still show `RUNNING`/`STREAMING` while cooperative cancellation is pending |
| `GET /runs/{run_id}/stream` | Optional `Last-Event-ID: <redis-stream-id>` | `200 text/event-stream`; replays events after the cursor and follows live events |

`POST /runs` performs bounded authenticated planning and HomeCare reads before accepting the job. Its `202` can therefore take longer than a pure enqueue call. If preparation fails, no run is queued. Retrying an identical `message_id` and body returns the same `run_id` and does not enqueue another job; changing the body under the same ID returns `409`. A stale version or busy conversation also returns `409`. The existing `POST /messages` JSON endpoint remains available and synchronous.

Statuses: `QUEUED`, `RUNNING`, `STREAMING`, `COMPLETED`, `FAILED`, `CANCELLED`. Only `COMPLETED` has a successful assistant reply. A worker crash or lost lease becomes `FAILED`; reconnecting never restarts generation.

## SSE wire format

The SSE `id` is the Redis Stream ID, such as `1733600000000-0`. Event payloads are bounded JSON. A typical successful stream is:

```text
id: 1733600000000-0
event: status
data: {"status":"RUNNING"}

id: 1733600000100-0
event: delta
data: {"text":"Xin "}

id: 1733600000150-0
event: delta
data: {"text":"chào."}

id: 1733600000160-0
event: done
data: {"status":"COMPLETED","run_id":"<uuid>","version":1}

```

Other terminal events are `error` with `{"status":"FAILED"}` and `cancelled` with `{"status":"CANCELLED"}`. Heartbeats are SSE comments (`: keepalive`) and carry no text. A client appends only new `delta` events, records the last applied Redis ID, and reconnects to the **same run** with `Last-Event-ID`. IDs are strictly ordered within one run; discard any ID already applied. `GET /stream` never starts another model call or tool read. A disconnect only closes the subscription.

Active-run events are retained without trimming. The Redis stream expires 24 hours after a terminal event. If terminal stream data is missing, the SSE endpoint emits a terminal snapshot without an `id`; a completed snapshot includes `reply`, `run_id`, and `version`. Treat that `reply` as a **replacement** for accumulated text, not an appended delta. Always reconcile uncertain terminal outcomes with `GET /runs/{run_id}`. A malformed `Last-Event-ID` returns `422`; Redis unavailable at connection time returns `503`. Never place the JWT or customer text in query parameters.

## Generation and durability

The authenticated request executes the existing `ReplyPlan`/tool/evidence pipeline and produces a verified deterministic source text. The background worker uses native Pydantic AI streaming to generate that text token by token. Each cumulative model prefix must match the verified source before its new delta enters Redis. This deliberately limits phrasing in the backend-first slice; a more expressive writer needs an approved segment validator that can prevent unsupported claims before emission. The concatenated successful deltas equal the PostgreSQL reply. No bearer token is stored in the run, RabbitMQ job, or Redis stream. RabbitMQ carries only `run_id`.

PostgreSQL holds the run, final reply, and an outbox row committed together. The worker republishes unpublished rows with RabbitMQ publisher confirms. Duplicate deliveries are safe through a single PostgreSQL claim. The queue is durable, uses persistent messages, prefetch 1, explicit acknowledgements and a dead-letter queue. Unhandled broker/DB consumer failures are dead-lettered; abandoned runs are marked failed by the lease sweeper. The worker does not automatically regenerate after partial output.

## Local deployment and verification

Use [the Compose overlay](../../../homecare-api/compose.ai.yml) with the existing application Compose file. Supply a **dedicated AI PostgreSQL URL**, AI RabbitMQ URL, a local model URL reachable from containers, matching Gateway secret/JWT settings, and a migrated AI schema. The overlay runs `ai-api` and `ai-worker` from one image and supports `--scale ai-worker=2`; it does not publish an AI host port. Database migrations require the project approval gate before execution.

Automated checks live in `tests/unit/test_conversation_api.py`, `test_worker.py`, `test_run_stream.py`, `tests/integration/test_run_backends.py`, and `test_model_streaming.py`. The backend integration test requires disposable `AI_TEST_POSTGRES_URL` (database name `ai_test`) and `AI_TEST_RABBITMQ_URL`. The optional genuine local model test requires `AI_TEST_OLLAMA=1` and an installed `qwen3.5:9b` model. Gateway streaming/CORS tests live in `homecare-api/services/gateway-service`.
