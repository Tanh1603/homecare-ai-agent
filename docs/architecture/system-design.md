# System Architecture (V2)

> **Status:** Active (V2) — Supersedes the earlier Phase 02 deferred-action proposal slice. See [action-execution.md](action-execution.md) for the historical deferred-write design.

## 1. Architectural Boundary

HomeCare AI Agent is a **Python modular monolith** deployed behind Spring Cloud Gateway. It implements **Domain-Grounded Read-Only Workflows with Native UI Handoff**:

- **HomeCare Java microservices** own domain rules, authorization, transactions, pricing, slot allocation, inventory, payments, and persisted outcomes.
- **HomeCare AI Agent** owns AI conversation state, model orchestration, read-only tool calls, deterministic Vietnamese rendering, validated UI block assembly, and Phase 08 study telemetry.
- **Android Customer App** hosts both traditional Manual workflows and the AI Assistant screen. All state-changing customer actions (booking, cancellation, payment, returns) execute natively against Java APIs.

## 2. Deployment & Data Flow

```mermaid
flowchart TB
  Android["Android Customer App\n(Manual + AI Assistant)"] -->|Bearer JWT| GW["Spring Cloud Gateway"]
  GW -->|Manual & Write Actions| Java["HomeCare Java Microservices\n(Household, Provider, Booking,\nCommerce, Review)"]
  GW -->|X-Internal-Gateway-Secret + JWT| API["FastAPI AI API\n(/api/v1/ai/*)"]
  API --> RT["Pydantic AI Runtime (B / C / D)"]
  RT --> LLM["LLM Endpoint\n(Ollama / OpenAI-compatible)"]
  RT --> Tools["21 Read-Only Tools"]
  Tools -->|Allowlisted HTTPX| GW
  RT --> PG[("Dedicated AI PostgreSQL\n4 tables (Alembic 0001..0004)")]
  PG -->|Outbox + Publisher Confirms| MQ["RabbitMQ (ai.runs + DLQ)"]
  MQ --> Worker["AI Worker\n(Direct Verified Streaming)"]
  Worker --> Redis["Redis Streams"]
  Redis -->|SSE + Last-Event-ID| API
```

## 3. Data Ownership (AI PostgreSQL)

| Table | Purpose |
|---|---|
| `ai_conversations` | Owner-scoped conversation header, trusted runtime `condition` (`B`/`C`/`D`), optimistic `version`, `busy` lease, `active_task_id`, `issued_refs` snapshot |
| `ai_turns` | Individual turn prompt, `message_id` + `fingerprint` (idempotency), `prepared_context`, `reply`, `reply_meta` (including `ui_blocks`), `usage`, `status`, worker lease & `cancel_requested` |
| `ai_run_outbox` | Transactional outbox ensuring every committed `ai_turns` run is published to RabbitMQ with Publisher Confirms |
| `ai_study_telemetry_events` | Owner-scoped Phase 08 usability study events (`MANUAL` vs `AI_ASSISTED`, `BigInteger` client timestamp, allowlisted metadata) |

No customer Bearer JWT is persisted in PostgreSQL, RabbitMQ, or Redis.

## 4. Failure Isolation

- Manual customer workflows remain completely independent of AI API, Worker, Redis Streams, RabbitMQ AI queue, and LLM availability.
- If preparation fails during `POST /runs`, no run is enqueued and `503` is returned.
- If a worker crashes mid-stream, its lease expires and the lease sweeper marks the run `FAILED`; reconnecting never restarts model execution or duplicates tool calls.
