# HomeCare AI Agent — Conversation Lifecycle & Chaos Tests

**Test Suites:**
- `tests/unit/test_lifecycle_chaos.py`
- `tests/unit/test_rolling_migration_compat.py`

**Observed Result:** All lifecycle, concurrency/chaos, and rolling-migration tests **PASS** (included in `404 passed, 6 skipped`).

## 1. Run State Machine & Precedence Rules

Allowed statuses (`VARCHAR`, no native PG `ENUM`):  
`QUEUED` → `RUNNING` → `STREAMING` → `{COMPLETED, FAILED, CANCELLED, TIMED_OUT}` (with `AI_ENABLE_TIMED_OUT_STATUS=false` mapping timeout to `FAILED` + `error_code="RUN_TIMED_OUT"`).

**Cancel-vs-Deadline Precedence:**
- If `cancel_requested_at` is set before terminal commit, `CANCELLED` takes precedence over `TIMED_OUT` unless `deadline_at` had already expired before `cancel_requested_at`.
- Terminal statuses are immutable: once in `TERMINAL_RUN_STATUSES`, late worker writes are rejected (`0 rows`) and increment `stale_write_rejections_total`.

## 2. Canonical Lock Order (Deadlock Prevention)

All multi-table transactions acquire row locks in strict order:
```text
ai_conversations (if touched) → ai_turns → ai_quota_reservations → ai_user_quotas
```
- **Sweeper Separation:** `reconcile_expired_reservations()` only settles reservations whose `ai_turns` row is already terminal; if non-terminal, it **skips** and leaves recovery to `recover_stale_leases()` so the two sweepers never invert lock order.

## 3. Chaos & Failure-Injection Scenarios Verified

| Scenario | Test Coverage | Verified Invariant |
| --- | --- | --- |
| **Idempotency Replay** | Duplicate `idempotency_key` on `claim()` | Returns existing turn without double-reserving quota |
| **Concurrent Quota Contention** | Parallel claims exceeding concurrent/daily cap | Atomic reservation rejects excess claims cleanly (`QuotaExceededError`) |
| **Midnight Rollover (`Asia/Ho_Chi_Minh`)** | Reservation created on VN date `D`, settled on `D+1` | Settlement reconciles against `reservation.quota_date` (`Asia/Ho_Chi_Minh`), never corrupting `D+1` budget |
| **Stale Worker Fencing** | Old worker with outdated `lease_epoch` attempts `heartbeat_run` / `mark_streaming` / `finish_run` | Returns `False`, leaves DB untouched, increments `stale_write_rejections_total` |
| **`finish_run` 0-row CAS Miss** | `cancel_requested_at` or `deadline_at` fires during execution | Worker calls `inspect_run_state()` → transitions cleanly via `stop_run()` under precedence rules |
| **Outbox Re-queue Reset** | Lease recovery re-queues failed attempt (`attempt_count < max_attempts`) | Resets `published=False, created_at=now` on existing `RunOutboxRow` (no `UNIQUE(run_id)` conflict) |
| **Sweeper Deadlock Safety** | `reconcile_expired_reservations()` encounters active non-terminal turn | Skips without calling lease recovery; updates `quota_reconciliation_backlog` gauge |
| **`UNKNOWN` Usage Settlement** | Provider returns no token usage | Persists `usage_status="UNKNOWN"` in both `ai_quota_reservations` and `TurnRow.usage`; settles safely |
| **Redis Disconnect Mid-Run** | Pub/Sub drops during active run | `CooperativeCancellationMonitor` reconnects with DB re-read and falls back to DB polling, cancelling child `asyncio.Task` |
| **Mid-Stream Client Disconnect** | SSE consumer disconnects while worker streams | Run continues or cancels cleanly per API contract without leaking DB sessions or reservations |
| **Alembic `0007` Upgrade/Downgrade** | Real Alembic migration on SQLite schema | Upgrade adds columns/tables cleanly; downgrade maps `TIMED_OUT -> FAILED` preserving `usage.error_code="RUN_TIMED_OUT"` |
| **Rolling Old/New Worker Compat** | Old worker flag-off + new worker flag-on coexistence | Both operate safely against schema `0007` |

## 4. Real PostgreSQL, RabbitMQ & Redis Verification (Observed)

Executed against real local PostgreSQL (`127.0.0.1:5432/ai_test`), RabbitMQ, and Redis:
- **Alembic `0001..0007` Upgrade on Real PostgreSQL:** PASS (`0007_prod_readiness_quota_lease`), plus live upgrade of DEV `ai_agent_db` (`0006 -> 0007`).
- **10-Thread Atomic Quota Contention (`FOR UPDATE`, cap=2):** PASS (`claimed=2, rejected=8`, `2` `RESERVED` rows). Also caught and fixed a real PostgreSQL-only first-insert race (`UniqueViolation` on `ai_user_quotas_pkey`) using `INSERT ... ON CONFLICT (owner_id) DO NOTHING` + `SELECT ... FOR UPDATE`.
- **8-Thread Concurrent Sweepers (`FOR UPDATE SKIP LOCKED`):** 4 `recover_stale_leases` + 4 `reconcile_expired_reservations` threads recovered `[1, 2, 2, 1]` (`sum=6`) with **0 deadlocks** and **0 duplicate recoveries**.
- **Stale-Epoch Fencing on Real PostgreSQL:** PASS (`stale_ok=False, fresh_ok=True, new_epoch=3`).
- **Integration Suite (`tests/integration/test_run_backends.py` + `tests/test_env_profiles.py`):**
  - `test_real_postgres_rabbit_redis_duplicate_delivery_and_replay` → **PASSED**
  - `test_two_workers_finish_independent_runs_and_reconcile_missing_terminal_event` → **PASSED**
  - `test_compose_validates_all_profiles_and_fails_fast_when_incomplete` → **PASSED**
  - Remaining 3 skipped tests require local Ollama (`qwen3.5:9b`) or isolated `homecare-e2e` mock JWKS stack.
