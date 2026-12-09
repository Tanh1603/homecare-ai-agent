# Resumable AI Streaming Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The user forbids commits, pushes, merges, rebases, resets, and PR creation; omit those actions from every task.

**Goal:** Add authenticated run-based AI generation with RabbitMQ workers, validated Redis Stream deltas, owner-scoped GET SSE replay/cancellation, and backend runtime evidence while preserving the JSON conversation API.

**Architecture:** A bounded authenticated request performs existing planning/tool reads and stores a minimal verified snapshot in PostgreSQL with an `ai_turns` run and outbox entry. A RabbitMQ worker claims the run and streams validated customer text from the snapshot into Redis; PostgreSQL is durable status/history. SSE only reads existing events. The existing Gateway route forwards both JSON and SSE.

**Tech Stack:** Python 3.12.16, FastAPI, Pydantic AI, SQLAlchemy/Alembic, PostgreSQL, RabbitMQ, Redis Streams; Spring Cloud Gateway and Docker Compose only where needed.

**Spec:** `docs/architecture/conversation-design.md` § “Approved additive streaming contract (2026-12-08)”.

## Global Constraints

- Backend only: do not change `homecare-web` or `homecare-mobile`.
- Preserve `POST /api/v1/ai/conversations/{id}/messages` JSON behavior, owner scope, JWT validation, and the existing `ReplyPlan`/tool/evidence pipeline.
- No bearer token in PostgreSQL, RabbitMQ, Redis, SSE cursor/query, or logs. No new identity issuer or broadened workload token.
- Reuse the existing PostgreSQL/Redis/RabbitMQ deployments and one AI image with API and worker entrypoints.
- No Git history operations. No `clean`, publish, deploy, or database migration execution without explicit approval under root `AGENTS.md`.
- Run focused failing/passing checks for each code task and review at task boundaries; distinguish mocked checks from real integration evidence.

## Review Focus

1. Same `message_id` with changed body must conflict; retry with identical body must return the same `run_id` without a second job.
2. A foreign run ID must return 404 before any Redis access.
3. A disconnect during SSE must leave the worker running; reconnect must not invoke the model again.
4. A worker crash after partial deltas must never repeat those deltas as a fresh generation.
5. A terminal PostgreSQL commit without a Redis terminal event must still reconcile through GET.

## File map

| File | Responsibility |
|---|---|
| `src/homecare_ai/conversation/repository.py`, `migrations/versions/0003_resumable_runs.py` | Run fields, transactional outbox, CAS claim/cancel/finalization |
| `src/homecare_ai/conversation/service.py`, `agents/runtime.py`, `conversation/api.py`, `conversation/schemas.py` | Shared planning/evidence path and REST contracts |
| `src/homecare_ai/queue.py`, `src/homecare_ai/worker.py` | RabbitMQ publication/consumption and recovery |
| `src/homecare_ai/stream.py`, `src/homecare_ai/agents/streaming_reply.py` | Redis events, replay, validated model-generated text |
| `src/homecare_ai/main.py`, `src/homecare_ai/config.py` | API lifecycle and bounded settings |
| `homecare-api/services/gateway-service/...`, `homecare-api/compose.app.yml`, `homecare-ai-agent/Dockerfile` | Gateway compatibility and API/worker deployment |

### Task 1: Durable run model and transactional dispatch state

**Files:** Modify `src/homecare_ai/conversation/repository.py`; create `migrations/versions/0003_resumable_runs.py`; add focused `tests/unit/test_run_store.py` and PostgreSQL integration test.

**Interfaces:** `ConversationStore.enqueue_run(owner_id, conversation_id, turn, prepared_context) -> (ClaimStatus, TurnRow)`; `claim_run(run_id, worker_id, lease_seconds) -> TurnRow | None`; `cancel_run(owner_id, conversation_id, run_id) -> TurnRow | None`; `finish_run(run_id, worker_id, outcome) -> bool`; `pending_publications(limit)` and `mark_published(outbox_id)`.

- [ ] Write tests for replay/conflict, owner isolation, atomic run+outbox commit, CAS claim, duplicate claim, lease expiry, cancellation/completion race, and one final reply.
- [ ] Run the focused tests; record the expected failure.
- [ ] Add only missing `ai_turns` fields and a small outbox table; preserve existing rows and unique constraints.
- [ ] Rerun focused tests and inspect migration SQL/target; do not apply migration to a running database without approval.

### Task 2: Shared authenticated preparation and run REST API

**Files:** Modify `src/homecare_ai/agents/runtime.py`, `conversation/service.py`, `conversation/api.py`, `conversation/schemas.py`, `main.py`; extend `tests/unit/test_conversation_api.py` and `test_conversation_service.py`.

**Interfaces:** Extract `prepare_turn(...) -> PreparedTurn` from the current execution path; keep `process_turn(...) -> TurnView` using it. Add `POST /conversations/{id}/runs` returning `202 RunView`, `GET /conversations/{id}/runs/{run_id}`, and owner-scoped cancel. `PreparedTurn` holds a validated `ReplyPlan` and minimal evidence snapshot, never bearer credentials.

- [ ] Write failing API tests for auth, owner/version/idempotency, `202`, replay, status, cancellation, and unchanged JSON endpoint.
- [ ] Refactor one shared planning/evidence path and persist a queued run plus outbox before returning `202`.
- [ ] Verify focused tests, including a scan/assertion that prepared context and queue payload contain no token.

### Task 3: Reliable RabbitMQ dispatch and worker ownership

**Files:** Create `src/homecare_ai/queue.py`, `src/homecare_ai/worker.py`; modify `config.py`; add `tests/unit/test_queue.py` and controlled PostgreSQL/RabbitMQ integration test.

**Interfaces:** `publish_pending_runs()` confirms durable `run_id` messages before marking outbox published; `consume_run(run_id, worker_id)` claims before generation and explicitly ack/nack/dead-letters; a bounded sweeper resolves abandoned leases.

- [ ] Write failing tests for publish failure window, duplicate delivery, bounded retry/dead letter, crash/restart, and two independent worker claims.
- [ ] Implement native AMQP plumbing with one dedicated durable queue, publisher confirms, manual ack, bounded prefetch/concurrency, and graceful shutdown.
- [ ] Run focused tests, then real RabbitMQ/PostgreSQL integration checks. Record actual infrastructure target and outcomes.

### Task 4: Validated model streaming and Redis event transport

**Files:** Create `src/homecare_ai/agents/streaming_reply.py`, `src/homecare_ai/stream.py`; modify `worker.py` and `config.py`; add `tests/unit/test_streaming_reply.py` and Redis integration test.

**Interfaces:** `stream_validated_reply(prepared_turn) -> AsyncIterator[str]` emits bounded, evidence-checked customer text; `RunEventStream.append(run_id, event_type, payload) -> stream_id`; `read_after(run_id, cursor, block_ms) -> events`. Final successful delta concatenation equals persisted reply.

- [ ] Write failing checks proving first validated delta arrives before model completion, unsupported claims never enter Redis, exact business values use deterministic rendering, ordered IDs/replay, and terminal append failure leaves durable completion recoverable.
- [ ] Use the installed Pydantic AI native streaming API; never emit raw `ReplyPlan` JSON or unchecked model text. Add Redis `XADD`/`XREAD`, bounded payloads, active-run retention, terminal TTL.
- [ ] Run focused model-fake checks and real Redis integration checks.

### Task 5: Owner-scoped GET SSE and explicit cancellation

**Files:** Modify `conversation/api.py`, `conversation/service.py`, `main.py`; add `tests/unit/test_run_sse_api.py` and Redis/PostgreSQL integration test.

**Interfaces:** `GET /conversations/{id}/runs/{run_id}/stream` returns `text/event-stream` with Redis IDs; accepts `Last-Event-ID`; `POST .../cancel` updates durable state and cooperatively stops active generation.

- [ ] Write failing tests for foreign-owner 404 before Redis access, replay-to-live cursor, duplicate prevention, heartbeat, expired cursor recovery, client disconnect without cancellation, queued/active cancellation, and completion race.
- [ ] Implement bounded `XREAD` loop and cleanup; reconcile missed terminal events from PostgreSQL. Ensure cancellation never persists a successful assistant message.
- [ ] Run focused and real Redis/PostgreSQL tests using an authenticated SSE client.

### Task 6: Gateway, deployment, and backend contract verification

**Files:** Add `homecare-ai-agent/Dockerfile`; modify `homecare-api/compose.app.yml` and only the Gateway route/config/tests if measured SSE buffering or timeout requires it; update AI `README.md` and architecture contract docs. Do not touch Web/Mobile.

- [ ] Add failing Gateway route/auth/SSE passthrough checks where source behavior is insufficient; preserve blacklist, JWT, correlation, and non-streaming routes.
- [ ] Add API and worker services from the same AI image with shared PostgreSQL/Redis/RabbitMQ, no fixed worker container name or host port, bounded settings and health checks.
- [ ] Verify Compose configuration without starting migrations/deploying; then run authorized local backend E2E with two workers, curl/SSE client, disconnect/reconnect, duplicate job, cancellation, terminal-event loss, and current JSON endpoint.
- [ ] Record exact commands, exit codes, traces, limits, and final REST/SSE event contract. Perform Superpowers code review, Ponytail review, and verification-before-completion.

## Self-review gate

Before coding each task, compare its tests and interfaces with the approved spec. After each task, review actual diff and focused evidence. Never claim the whole feature complete from a single phase or mocked test. No commit step applies because the user explicitly prohibited Git history operations.
