# HomeCare AI Agent — Release Checklist

**Branch:** `feat/ai-production-readiness` (base `develop` @ `2f814e2`)  
**Scope:** Production Readiness (Atomic Quota, Lease Fencing, Cooperative Cancellation, Thin `ToolGateway`, Expand-Contract Migration `0007`, SLO Metrics & Alerting)

## 1. Automated Verification Gates (Observed)

| Gate | Command | Result | Status |
| --- | --- | --- | --- |
| Lint | `uv run --no-sync ruff check src tests migrations scripts` | `All checks passed!` | PASS |
| Format | `uv run --no-sync ruff format --check src tests migrations scripts` | `104 files already formatted` | PASS |
| Typecheck | `uv run --no-sync pyright src tests migrations scripts` | `0 errors, 0 warnings, 0 informations` | PASS |
| Unit & Contract Tests | `uv run --no-sync pytest -q` | `404 passed, 6 skipped` | PASS |
| Tool Matrix (`21 × 9`) | `tests/unit/test_tool_gateway_matrix.py` | `189` matrix cases + circuit breaker/enum/isolation tests | PASS |
| Lifecycle & Chaos Tests | `tests/unit/test_lifecycle_chaos.py` | Quota contention, midnight rollover, fencing, cancel-vs-deadline, sweeper deadlock safety, Redis disconnect | PASS |
| Rolling Migration Compat | `tests/unit/test_rolling_migration_compat.py` | Alembic `0007` upgrade/downgrade (`TIMED_OUT -> FAILED`) + old/new worker compat | PASS |
| Layer Boundary Check | `tests/unit/test_client_boundaries.py` | `clients/homecare/` isolated from `agents`/`conversation`/`tools` | PASS |

## 2. Correctness Invariants & Refinements Sign-Off

- [x] **Canonical Lock Order:** `ai_conversations` → `ai_turns` → `ai_quota_reservations` → `ai_user_quotas`. Quota Reconciliation Sweeper never calls Lease Recovery under reservation lock (skips non-terminal turns).
- [x] **Fenced Worker Transitions:** `claim_run`, `heartbeat_run`, `mark_streaming`, `finish_run`, `stop_run` **mandate** matching `(worker_id, lease_epoch)` AND active `lease_until > NOW()` (rejecting `NULL`/expired leases or missing/stale `lease_epoch` and incrementing `stale_write_rejections_total`).
- [x] **`finish_run` 0-row CAS Miss:** Worker re-reads via `inspect_run_state` — if still owner and blocked by `cancel_requested_at` or `deadline_at`, calls `stop_run` under Cancel-vs-Deadline precedence; if fencing lost or already terminal, exits quietly and increments `stale_write_rejections_total`.
- [x] **Atomic Quota & Midnight Rollover (`Asia/Ho_Chi_Minh`):** `ai_quota_reservations.quota_date` binds settlement to the reservation's Vietnam (`Asia/Ho_Chi_Minh`) date; `usage_status` (`KNOWN | ESTIMATED | UNKNOWN`) persisted in both `ai_quota_reservations` and `TurnRow.usage`.
- [x] **Outbox Re-queue Safety:** Lease recovery resets `published=False, created_at=now` on existing `ai_run_outbox` row (no `UNIQUE(run_id)` violation).
- [x] **Thin `ToolGateway` & Circuit Breaker:** 8-stage middleware wrapping Backend HTTP and Web Search; `UpstreamCircuitBreaker` counts 1 failure per logical call after read-only retries exhaust and never counts `CancelledError`, `4xx`, or `InputSchemaValidator`.
- [x] **Expand-Contract Migration `0007`:** `VARCHAR` status column (no PG `ENUM` lock), nullable/defaulted columns, `ai_enable_timed_out_status` defaults to `False` for safe rolling rollout, reversible downgrade mapping `TIMED_OUT -> FAILED` with `usage.error_code = "RUN_TIMED_OUT"`.

## 3. Deployment & Rollback Readiness

| Step | Action | Verification |
| --- | --- | --- |
| 1. Expand DB | Run `alembic upgrade head` (`0007`) while old pods serve traffic | `0007` only adds nullable/defaulted columns & 2 new tables |
| 2. Rollout Code (Flag Off) | Deploy new `ai-api` & `ai-worker` with `AI_ENABLE_TIMED_OUT_STATUS=false` | Old/new workers coexist; timeouts map to `FAILED` (`RUN_TIMED_OUT`) |
| 3. Enable `TIMED_OUT` | Set `AI_ENABLE_TIMED_OUT_STATUS=true` once all pods are on new image | SSE & API emit `TIMED_OUT` cleanly |
| 4. Observability | Scrape `/metrics` and load `docs/quality/ALERT_RULES.yml` | Alerts armed for reservation aging, reconciliation backlog, timeout rate, stale-write spikes, circuit breaker opens |
| 5. Emergency Rollback | Flip `AI_ENABLE_TIMED_OUT_STATUS=false` → rollback image → optional `alembic downgrade 0006` | `TIMED_OUT` rows safely remapped to `FAILED` without data loss |

## 4. Real PostgreSQL & DEV Rollout Verification (Observed)

- [x] Executed `alembic upgrade head` (`0006_conv_crud_attachments -> 0007_prod_readiness_quota_lease`) on DEV PostgreSQL (`ai_agent_db`) and rolled out rebuilt `homecare-ai-agent-dev-ai-api-1` & `homecare-ai-agent-dev-ai-worker-1` (`Healthy`, `/ready` 200, `/metrics` 200).
- [x] Verified real PostgreSQL `FOR UPDATE` atomic quota contention (10 threads, cap=2 → 2 claimed / 8 rejected), `FOR UPDATE SKIP LOCKED` concurrent sweepers (0 deadlocks, exact 6/6 recovered), and stale-epoch fencing; fixed real Postgres first-insert `ai_user_quotas_pkey` race via `ON CONFLICT DO NOTHING`.
- [x] Verified `test_real_postgres_rabbit_redis_duplicate_delivery_and_replay`, `test_two_workers_finish_independent_runs_and_reconcile_missing_terminal_event`, and `test_compose_validates_all_profiles_and_fails_fast_when_incomplete` **PASS** on live Postgres/RabbitMQ/Redis/Docker.
- [ ] Run post-deploy load/soak test against live AKS/staging pods to tune alert thresholds in `ALERT_RULES.yml` against production traffic baselines.
- [ ] Merge PR #19 after peer review and green GitHub Actions CI.
