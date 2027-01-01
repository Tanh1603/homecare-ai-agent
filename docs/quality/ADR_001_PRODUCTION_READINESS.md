# ADR-001: AI-Agent Production Readiness Boundaries

**Status:** Approved & Implemented (Branch `feat/ai-production-readiness`)  
**Scope:** `homecare-ai-agent` — Quota Ledger & Reservation, Fenced Run State Machine, Cooperative Cancellation, Thin `ToolGateway`, Expand-Contract Rolling Migration, and SLO Observability.

## 1. Lock Ordering (Deadlock Prevention)

Every multi-table database transaction MUST acquire row locks in strict canonical order:

1. `ai_conversations` (if touched)
2. `ai_turns`
3. `ai_quota_reservations`
4. `ai_user_quotas`

**Sweeper isolation rule:** The Quota Reconciliation Sweeper MUST NEVER invoke Lease Recovery while holding a lock on `ai_quota_reservations`. If the associated `ai_turns` row is non-terminal (`QUEUED`, `RUNNING`, `STREAMING`), Reconciliation skips it so the Lease Recovery Sweeper handles it independently in canonical lock order.

## 2. Run State Machine, Fencing Token & Precedence

- **Non-terminal states:** `QUEUED`, `RUNNING`, `STREAMING`
- **Immutable terminal states:** `COMPLETED`, `FAILED`, `CANCELLED`, `TIMED_OUT` (when `AI_ENABLE_TIMED_OUT_STATUS=false` during Expand phase, deadline expiry records `FAILED` with `error_code="RUN_TIMED_OUT"`).
- **Fencing guard on every worker write & heartbeat:**
  `WHERE id = :run_id AND lease_epoch = :epoch AND worker_id = :worker_id AND lease_until > NOW() AND status NOT IN ('COMPLETED','FAILED','CANCELLED','TIMED_OUT')`
- **Cancel vs. Deadline Precedence:**
  1. Deadline (`NOW() >= deadline_at`) is checked directly inside every terminal transition (not solely by sweepers).
  2. If `cancel_requested = true` AND `cancel_requested_at <= deadline_at` → **`CANCELLED`**.
  3. Otherwise, the first winning CAS transaction determines the immutable terminal state; any subsequent stale write is rejected and increments `stale_write_rejections_total`.
- **`finish_run` 0-row CAS miss handling:** Worker re-reads the run row. If `(lease_epoch, worker_id)` still matches the worker but `cancel_requested` or `deadline_at` blocked completion, worker calls `stop_run` applying the Precedence Rule. If `lease_epoch` was lost or the run is already terminal, worker stops silently and increments `stale_write_rejections_total`.
- **Outbox Re-queue Strategy:** When Lease Recovery re-queues a run (`attempt_count < max_attempts` and `NOW() < deadline_at`), it increments `lease_epoch` and `attempt_count`, clears `worker_id` & `lease_until`, and resets the existing `ai_run_outbox` row (`published = false, created_at = NOW()`, inserting only if absent) — avoiding any `UNIQUE(run_id)` violation.

## 3. Atomic Quota, Reservation & Multi-Instance Reconciliation

- `ai_user_quotas(owner_id PK, quota_date, active_runs, reserved_tokens, actual_tokens, updated_at)`
- `ai_quota_reservations(id PK, run_id UNIQUE, owner_id, quota_date, reserved_amount, settled_amount, usage_status, status, expires_at, reconciled_at, created_at)`
- `quota_date` (`YYYY-MM-DD` in `Asia/Ho_Chi_Minh`) is stamped on reservation creation so midnight rollover during long runs settles accurately without corrupting the next day's `actual_tokens`.
- `usage_status` (`KNOWN | ESTIMATED | UNKNOWN`) is persisted in both `ai_quota_reservations.usage_status` and `ai_turns.usage["usage_status"]`. When a worker dies mid-LLM without recorded usage (`UNKNOWN`), settlement retains conservative `reserved_amount` (never defaulting to `0`).

## 4. Cooperative Cancellation & End-to-End Propagation

- PostgreSQL (`ai_turns.cancel_requested` / `cancel_requested_at`) is the source of truth; Redis Pub/Sub (`run:cancel:{run_id}`) is a latency optimization only.
- **Race-free worker sequence:** (1) Claim run in DB (bump `lease_epoch`) → (2) `SUBSCRIBE run:cancel:{run_id}` → (3) Re-read DB state (abort immediately if cancelled) → (4) Execute with cancellation propagated to child `asyncio.Task`s and controllable HTTP/LLM streams.
- On Redis disconnect/reconnect: continuous DB polling fallback remains active; upon reconnect, re-subscribe and immediately re-read DB state.
- **Billing caveat:** Closing a client/HTTP stream cannot guarantee immediate upstream LLM provider billing cutoff; settlement records `KNOWN` or conservative `ESTIMATED`/`UNKNOWN` usage accordingly.

## 5. Thin `ToolGateway` Middleware Order & Ownership

`HomeCareClient` remains pure HTTP transport. `ToolGateway` wraps ONLY the two existing adapters (`BackendHttpAdapter` for the 21 domain tools and `WebSearchAdapter` for `search_technical_web`):

1. `Cancellation / DeadlineCheck`
2. `BudgetGuard` (separating run deadline, tool-call count, and read/token budget)
3. `InputSchemaValidator` (4xx/validation errors never count against circuit breaker)
4. `PerUpstreamCircuitBreaker` (isolated per upstream; records **1 failure per logical call** after `TimeoutAndReadOnlyRetry` exhausts; NEVER counts `CancelledError`, `4xx`, or `InputSchemaValidator`)
5. `TimeoutAndReadOnlyRetry` (read-only only; never retries `4xx`, cancelled, or past-deadline calls)
6. `ToolAdapter`
7. `OutputSchemaValidator` (strict Pydantic validation + safe unknown-enum fallback)
8. `ErrorNormalizer` (maps `OK`, `EMPTY`, `REAUTH_REQUIRED`, `INACCESSIBLE`, `UNAVAILABLE`, `INVALID` + emits per-upstream latency metrics; single tool timeout returns tool-level `UNAVAILABLE` and never forces the whole run to `TIMED_OUT`)

## 6. Expand-Contract Rolling Deployment Plan (`0007_prod_readiness_quota_lease`)

1. **Expand (Migration `0007`):** Add nullable/default columns to `ai_turns` (`VARCHAR`, zero PostgreSQL native `ENUM`) and create `ai_user_quotas` + `ai_quota_reservations`. Old workers continue reading/writing `ai_turns` without schema errors.
2. **Deploy Compatible Code (`AI_ENABLE_TIMED_OUT_STATUS=false`):** New API/workers read both legacy rows (`lease_epoch=0`, `deadline_at=NULL`) and new fenced rows while still writing `FAILED` + `error_code="RUN_TIMED_OUT"` so old workers/clients never see an unfamiliar status during rolling rollout.
3. **Enable Contract (`AI_ENABLE_TIMED_OUT_STATUS=true`):** Once all pods run the new image, enable `TIMED_OUT` terminal writes.
4. **Downgrade Safety:** `alembic downgrade 0006_conv_crud_attachments` maps all `status='TIMED_OUT'` rows back to `status='FAILED'` while preserving `error_code='RUN_TIMED_OUT'` inside `ai_turns.usage` before dropping the new columns and quota tables.
