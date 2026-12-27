# HomeCare AI Agent

Domain-grounded Python AI service (**FastAPI + Pydantic AI + SQLAlchemy + Alembic + RabbitMQ + Redis**) powering the **HomeCare Customer AI Assistant** (Architecture V2 — Controlled Read-Only Workflows & Native UI Handoff).

---

## Project Overview

HomeCare AI Agent helps HomeCare customers inspect their household appliances, check warranties and maintenance schedules, search services and spare parts, review bookings, orders, quotations, and returns, and transition smoothly into native Android workflows.

The service implements a **unified Hybrid AI Chat** with three interaction strategies — users never select a separate mode:
1. **Grounded Answer:** read-only domain lookups rendered deterministically in Vietnamese with verified citations and UI cards.
2. **Confirmed In-chat Action:** simple maintenance operations (`set_maintenance_reminder`, `create_maintenance_schedule`) presented as editable/confirmable cards inside chat; **never executed autonomously** — Android calls the existing Java API only after explicit user tap (with `Idempotency-Key` protection on schedule creation).
3. **Contextual Native Handoff:** complex transactions (service booking, quotation review/approval, orders, payments, refunds) handed off to native Android screens with pre-validated context (`serviceId`, `preferredProviderId`, `confirmedDeviceId`), returning cleanly to the same conversation.

- **HomeCare Java microservices** remain the sole authoritative source for domain rules, authorization, inventory, pricing, bookings, quotations, payments, and warranties.

---

## Features

- **21 Typed Read-Only Business Tools** across Household Devices, Service Providers, Bookings/Quotations, Commerce/Orders/Returns, and Reviews.
- **Evidence-Grounded Vietnamese Renderer** with structured `ReplyPlan` and `presentation_intent` (`summary`, `comparison`, `recommendation`, `clarification`, `status`, `next_step`).
- **Direct Verified Streaming Pipeline** via PostgreSQL Outbox → RabbitMQ → Worker → Redis Streams → SSE (`Last-Event-ID` replay, cooperative cancellation, no redundant second LLM pass).
- **9 Validated Native UI Blocks** (`device_choice`, `saved_address_choice`, `service_card`, `product_card`, `warranty_card`, `maintenance_card`, `booking_card`, `order_card`, `quotation_card`) with actor-bound reference resolution and contextual Android booking handoff.
- **Conversation Persistence & History** with optimistic concurrency (`expected_version`), idempotent `message_id` + payload fingerprinting, cursor pagination (`before_version`), and active-run reconciliation.
- **Phase 08 Study Telemetry API** (`POST /api/v1/ai/telemetry/events`) separating usability study conditions (`MANUAL` vs `AI_ASSISTED`) from internal agent runtime conditions (`B`, `C`, `D`) with a strict metadata key allowlist.

---

## System Architecture

```mermaid
flowchart TD
  App["Android Customer App"] -->|Bearer JWT| GW["Spring Cloud Gateway"]
  GW -->|X-Internal-Gateway-Secret + JWT| API["FastAPI AI API (/api/v1/ai/*)"]
  API --> PG[("AI PostgreSQL\nai_conversations, ai_turns,\nai_run_outbox, ai_study_telemetry_events")]
  API --> RT["Pydantic AI Runtime\n(multi_agent_1x3: 1 Orchestrator + 3 Specialists)"]
  RT --> LLM["LLM Provider\n(Ollama / OpenAI-compatible)"]
  RT --> Tools["21 Read-Only Tools\n(Actor-Bound Opaque Refs)"]
  Tools -->|Allowlisted HTTPX| GW
  RT --> Render["Deterministic Vietnamese Renderer\n+ Validated UI Block Builders"]
  Render --> PG
  PG -->|Outbox + Publisher Confirms| MQ["RabbitMQ (ai.runs + DLQ)"]
  MQ --> W["AI Worker\n(Direct Verified Chunk Streaming)"]
  W --> Redis["Redis Streams"]
  Redis -->|SSE + Last-Event-ID| API
  API -->|SSE| GW
  GW -->|SSE| App
```

- **Database isolation:** AI owns its own PostgreSQL schema (`ai_conversations`, `ai_turns`, `ai_run_outbox`, `ai_study_telemetry_events`) and never queries HomeCare Java databases directly.
- **Manual independence:** HomeCare's traditional Manual screens communicate directly with Java services through Gateway and remain fully operational if the AI service or LLM provider is unavailable.

---

## Agent Architecture (1 Orchestrator + 3 Specialists)

One fixed production Pydantic AI runtime (`src/homecare_ai/agents/runtime.py`, `architecture = "multi_agent_1x3"`) — no `B/C/D` selector, no `AI_CONDITION` environment variable, and no LangGraph/CrewAI dependency:

| Agent | Name | Toolset | Role |
|---|---|---|---|
| **HomeCare Orchestrator** | `homecare_orchestrator` | `all_reads` (21 tools) | Answers simple lookups directly without unnecessary delegation; delegates complex tasks to specialists; validates evidence and emits `ReplyPlan`. |
| **Diagnostic Agent** | `diagnostic_agent` | None (context + image) | Text symptom analysis, multimodal image assessment (in-memory `BinaryContent`, no invented confidence scores), hazard escalation. |
| **Maintenance Planning Agent** | `maintenance_planning_agent` | `device_reads` (5 tools) | Device inventory, warranty, care history, multi-device planning (deterministic `maintenance_planner.py`), reminder proposals. |
| **Service & Lifecycle Agent** | `service_lifecycle_agent` | `service_lifecycle_reads` (16 tools) | Service catalog, providers, parts, compatibility, requests, quotations, bookings, payments, reviews, orders, returns. |

> **Usability study condition:** The sole formal study factor is `study_condition` (`MANUAL` vs `AI_ASSISTED`) in Phase 08 telemetry. Legacy `AI_CONDITION`, `agent_condition`, `B/C/D`, and `Study A/B` naming have been removed.

---

## Conversation and Streaming Lifecycle

```mermaid
sequenceDiagram
  participant Client as Android Client
  participant GW as Gateway
  participant API as FastAPI AI API
  participant RT as Pydantic AI + Renderer
  participant PG as AI PostgreSQL
  participant MQ as RabbitMQ
  participant W as AI Worker
  participant Redis as Redis Streams

  Client->>GW: POST /api/v1/ai/conversations/{id}/runs (TurnInput)
  GW->>API: Forward + X-Internal-Gateway-Secret
  API->>PG: Preflight (owner, version, idempotency)
  API->>RT: Run read-only tools -> validate ReplyPlan -> render Vietnamese + build ui_blocks
  RT-->>API: Verified source_text + ui_blocks
  API->>PG: Atomic commit (ai_turns + ai_run_outbox)
  API-->>Client: 202 Accepted (run_id, status=QUEUED)

  W->>PG: Poll outbox -> publish run_id (Publisher Confirms)
  MQ->>W: Deliver run_id (prefetch=1, manual ack)
  W->>PG: Claim run with lease (status=RUNNING)
  W->>Redis: Append status=RUNNING
  loop Direct verified chunk streaming (no 2nd LLM call)
    W->>PG: Check cancel_requested
    W->>Redis: Append delta chunk (word/newline boundary)
  end
  W->>PG: Persist final reply (status=COMPLETED)
  W->>Redis: Append done (reply_kind, requested_fields, ui_blocks)

  Client->>API: GET /runs/{run_id}/stream (optional Last-Event-ID)
  API->>Redis: Replay + follow live events
  Redis-->>Client: SSE frames (status, delta, done)
```

### Direct Verified Streaming Benefits (V2)

In V2, the worker streams `source_text` directly via `stream_direct_verified_reply()` (`agents/streaming_reply.py`) on natural word/newline boundaries instead of invoking a second LLM copy-writer pass:
- **Lower latency & zero extra token cost:** eliminates the second model inference round-trip per turn while preserving incremental SSE delivery.
- **Exact data consistency:** every emitted chunk is prefix-verified against the deterministic renderer's `source_text`, guaranteeing concatenated SSE deltas match the durable PostgreSQL `reply`.
- **Resilience:** preserves single-worker leases, outbox republication, idempotent `message_id` retries, cooperative cancellation (`POST /runs/{run_id}/cancel`), and `Last-Event-ID` reconnection.

*(No fabricated speedup percentages are reported here; benchmark figures require controlled live runtime measurement.)*

---

## Grounded Response and Native UI Integration

1. **Structured `ReplyPlan` & `presentation_intent`:** The model returns a strict `ReplyPlan` (`kind`, `evidence_refs`, `requested_fields`, `presentation_intent` ∈ `{summary, comparison, recommendation, clarification, status, next_step}`)—never free-form business facts or raw UUIDs.
2. **Deterministic Vietnamese Renderer (`agents/outputs.py`):**
   - Formats VND currency (`150.000 đ`), ratings (`4,8/5 (120 đánh giá)`), and explicit `0 đ` amounts without falsy fallbacks.
   - Preserves `inspectionFeePolicy`, `inspectionFeeWarning`, and mandatory warranty disclaimers (*"Hồ sơ bảo hành không đồng nghĩa yêu cầu bảo hành đã được chấp nhận."*).
   - Enforces fail-closed downgrades (`UNAVAILABLE`/`REAUTH_REQUIRED` → `unavailable`, `EMPTY` → `no_match`, `NEED_INPUT` → `saved_address` clarification, hazard symptoms → `safety_escalation`).
3. **9 Validated UI Blocks (`ui_blocks`):**
   - `device_choice`, `saved_address_choice`, `service_card`, `product_card`, `warranty_card`, `maintenance_card`, `booking_card`, `order_card`, `quotation_card`.
   - Every resource-backed card resolves its opaque reference through `ReferenceRegistry.resolve(..., actor_id)`; `order_card` and `quotation_card` fail closed (`None`) on invalid/cross-actor references.
4. **Contextual Native Handoff (Android):**
   - Selecting a `device_choice` persists `confirmedDeviceId` only after `POST /runs` succeeds (and preserves it across network-error retries).
   - Tapping **"Đặt lịch ngay"** on a `service_card` opens Android's native booking screen pre-populated with `serviceId`, `preferredProviderId`, and `deviceId`, where the native screen re-validates all terms against Java APIs.

---

## Security and Privacy

- **Zero-trust ingress:** Protected endpoints fail closed if `AI_GATEWAY_SECRET`, `AI_JWT_ISSUER`, or `AI_JWKS_URL` is missing; `X-Organization-Id` requests are rejected (`403`).
- **Actor-bound opaque references:** Java UUIDs are mapped to random run-local refs (`ReferenceRegistry`) bound to `actor_id` before entering model context. Cross-actor or cross-type refs fail closed without calling Gateway.
- **Address PII isolation:** Saved addresses are resolved server-side via `_resolve_confirmed_area()`. Selecting `saved_address_choice` sends `"[selection:saved_address]"` to the model (never forwarding street addresses, phone numbers, or user-defined address labels).
- **No token persistence:** Customer Bearer JWTs are used only for live Gateway read calls during `POST /runs` and are never stored in PostgreSQL, RabbitMQ, or Redis.
- **Study telemetry privacy (`POST /api/v1/ai/telemetry/events`):** Owner-scoped persistence in `ai_study_telemetry_events` with a strict metadata key allowlist (`selection_kind`, `response_kind`, `ui_block_count`, `card_type`, `source_screen`, `target_screen`, `handoff_target`, `error_category`, `retry_count`). Keys outside the allowlist (such as `reply_kind`, `customer_phone`, `token`, `prompt`) are rejected with `422`.
  - *Known limitation:* Metadata values are currently length-bounded strings/primitives rather than per-key enums, and Android sends telemetry fire-and-forget (events can be dropped on network failure).

---

## Technology Stack

- **Runtime:** Python `3.12.16`, `uv 0.13.8`
- **Web & Validation:** FastAPI, Uvicorn, Pydantic `>=2.14.4`, `pydantic-settings >=2.16.4`
- **Agent Framework:** `pydantic-ai-slim[openai] >=2.79.0` (Ollama or OpenAI-compatible endpoints)
- **HTTP & Auth:** HTTPX, `pyjwt[crypto] >=2.10.1` (Supabase JWKS `ES256`/`RS256`)
- **Persistence & Messaging:** SQLAlchemy `>=2.1.10`, Alembic `>=1.20.1`, `psycopg[binary] >=3.3.9`, Redis `>=8.2.0` (Streams), `aio-pika >=10.2.3` (RabbitMQ)
- **Quality & Testing:** Ruff, Pyright, Pytest, `pytest-asyncio >=1.5.0`

---

## Project Structure

```text
homecare-ai-agent/
├── src/homecare_ai/
│   ├── main.py, config.py, auth.py, database.py, observability.py
│   ├── queue.py, stream.py, worker.py
│   ├── agents/
│   │   ├── model.py              # Model factory (Ollama / OpenAI-compatible)
│   │   ├── context.py            # Run evidence store & opaque reference registry
│   │   ├── runtime.py            # Shared B/C/D Pydantic AI runtime
│   │   ├── outputs.py            # ReplyPlan, Vietnamese renderer, UI block builders
│   │   └── streaming_reply.py    # Direct verified chunk streaming
│   ├── clients/homecare/         # Allowlisted HTTPX clients (household, provider, booking, commerce, review)
│   ├── conversation/             # FastAPI router (api.py), schemas.py, service.py, repository.py
│   └── tools/                    # 21 read-only tools, evidence projection, actor-bound refs
├── migrations/versions/          # Alembic 0001..0004 (conversations -> study_telemetry_events)
├── scripts/                      # ollama_smoke.py, eval_live_test_gemini.py
├── docs/                         # Active technical docs, API contracts, research & archives
└── tests/                        # Unit, hardening/V2 contract, and opt-in integration tests
```

---

## Installation and Configuration

```powershell
cd C:\Projects\homecare\homecare-ai-agent
if (!(Test-Path .env)) { Copy-Item .env.example .env }
uv sync --locked
```

Key environment variables (full template in [.env.example](.env.example)):

| Variable | Purpose |
|---|---|
| `AI_CONDITION` | Server-assigned agent condition: `B` (default), `C`, or `D` |
| `AI_DATABASE_URL` | `sqlite:///...` (local dev/tests) or `postgresql+psycopg://...` (runtime; loopback-only unless `AI_ALLOW_REMOTE_DATABASE=true`) |
| `AI_MIGRATION_DATABASE_URL` | Optional distinct PostgreSQL URL for Alembic migrations |
| `AI_REDIS_URL`, `AI_RABBITMQ_URL` | Redis Streams and RabbitMQ broker URLs |
| `AI_GATEWAY_URL`, `AI_GATEWAY_SECRET` | HomeCare Gateway base URL and shared `X-Internal-Gateway-Secret` |
| `AI_JWT_ISSUER`, `AI_JWT_AUDIENCE`, `AI_JWKS_URL` | Supabase JWT verification settings (fail-closed if unset) |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY` | `ollama` or `openai-compatible`; remote hosts blocked unless `LLM_ALLOW_REMOTE=true` |
| `AGENT_REQUEST_LIMIT`, `AGENT_TOTAL_TOKEN_LIMIT`, `AGENT_TOOL_CALL_LIMIT` | Per-task shared usage budget |
| `WEB_SEARCH_ENABLED` | Opt-in technical web search (`false` by default — never silently enables paid providers) |
| `WEB_SEARCH_PROVIDER` | `duckduckgo` (default, no key required), `tavily`, `brave`, or `serper` |
| `WEB_SEARCH_API_KEY` | Optional API key for `tavily`/`brave`/`serper`; missing key degrades gracefully without crashing |
| `WEB_SEARCH_MAX_RESULTS`, `WEB_SEARCH_TIMEOUT_SECONDS` | Bounds per search (`5`, `8.0`s default) |

### Technical Web Search & Diagnostic Citations

`diagnostic_agent` and `maintenance_planning_agent` can call the read-only `search_technical_web` tool (`src/homecare_ai/tools/web_search.py`) for unrestricted appliance manufacturers without hardcoded brand/model/error-code tables or vector databases:

- **Supported use cases:** Public appliance error codes, manufacturer manuals, technical specifications, general troubleshooting, maintenance recommendations, and model-specific technical documentation.
- **Authoritative HomeCare boundaries (never use web search):** Service/product prices, inventory, provider availability, customer devices, saved addresses, personal warranties, bookings, orders, and maintenance history remain exclusively served by HomeCare internal tools.
- **Citation provenance & validation:** Validated search results are registered in run-scoped `HomeCareContext.web_sources` with opaque `source_id`s bound to `(actor_id, conversation_id, run_id)`. `build_diagnostic_block()` resolves final `UiBlock.sources` (`DiagnosticSource`) strictly server-side — rejecting fabricated, cross-user, cross-run, or unretrieved URLs, deduplicating by URL, and never trusting LLM-supplied metadata or `official_source=true` claims.
- **Privacy & data minimization:** Outbound queries are constructed only from validated structured technical fields (`appliance_type`, `brand`, `model`, `error_code`, `symptoms`, `technical_topic`). Raw customer messages, names, Vietnamese residential addresses, phones, emails, JWTs, UUIDs, booking/order/customer IDs, GPS coordinates, internal URLs, and serial numbers are rejected/stripped and never logged.
- **Diagnostic uncertainty & safety escalation:** External snippets are sanitized as untrusted data (prompt-injection patterns filtered). Deterministic hazard escalation (`safety_status="hazard"`) always overrides troubleshooting and suppresses routine action cards; assessments explicitly report uncertainty and missing information without fabricating definitive diagnoses.
- **Known limitations:** External web search does not verify official domain ownership (`official_source` defaults to `false` for unverified external references); search availability depends on outbound network access and upstream provider rate limits.

#### Verifying Active Worker Search Readiness

```powershell
# Local Docker Compose (confirm WEB_SEARCH_* env propagation to ai-api and ai-worker)
docker compose --env-file .env.dev -f compose.ai-agent.yml exec ai-worker python -c "from homecare_ai.config import get_settings; s=get_settings(); print(s.web_search_enabled, s.web_search_provider, s.web_search_max_results, s.web_search_timeout_seconds)"
```

---

## Running the Application

### 1. Apply Database Migrations

```powershell
$env:AI_DATABASE_URL='postgresql+psycopg://USER:PASSWORD@127.0.0.1:5432/homecare_ai'
uv run --no-sync alembic upgrade head
```

### 2. Start API and Worker

```powershell
# Terminal 1 — FastAPI HTTP/SSE server
uv run --no-sync uvicorn homecare_ai.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — RabbitMQ -> Redis Streams background worker
uv run --no-sync python -m homecare_ai.worker
```

For standalone Docker Compose (`compose.ai-agent.yml`), copy the target profile template (`.env.dev.example`, `.env.test.example`, or `.env.prod.example`) and run with `--env-file`:

```powershell
Copy-Item .env.dev.example .env.dev
docker network inspect homecare-shared 2>$null
if ($LASTEXITCODE -ne 0) {
    docker network create homecare-shared
}
docker compose --env-file .env.dev -f compose.ai-agent.yml up -d --build
# Optional one-shot Alembic migration:
docker compose --env-file .env.dev -f compose.ai-agent.yml --profile migrate run --rm ai-migrate
```

Switch to isolated `TEST` (`homecare-test-shared`, `ai_test`, Redis `/1`, RabbitMQ `/test`) or `PROD` by changing `--env-file .env.test` / `--env-file .env.prod`. Azure DEV remains managed independently via `deploy/azure/`.

---

## API Overview

Base prefix: `/api/v1/ai` (all responses wrapped in HomeCare `ApiEnvelope`). Full request/response schemas and SSE wire examples are documented in [docs/api/run-streaming.md](docs/api/run-streaming.md).

| Method & Path | Description |
|---|---|
| `GET /health`, `GET /ready` | Liveness and readiness probes |
| `POST /api/v1/ai/conversations` | Create an owner-scoped conversation |
| `GET /api/v1/ai/conversations` | List conversations with `preview` and `active_run_id` |
| `GET /api/v1/ai/conversations/{id}` | Fetch conversation metadata |
| `GET /api/v1/ai/conversations/{id}/messages` | Paginated ascending turn history (`before_version`, `limit`) with `ui_blocks` |
| `POST /api/v1/ai/conversations/{id}/runs` | Plan, ground, and enqueue an async run (`202 Accepted`) |
| `GET /api/v1/ai/conversations/{id}/runs/{run_id}` | Reconcile durable run state and final reply from PostgreSQL |
| `GET /api/v1/ai/conversations/{id}/runs/{run_id}/stream` | Stream SSE events from Redis Streams (`Last-Event-ID` supported) |
| `POST /api/v1/ai/conversations/{id}/runs/{run_id}/cancel` | Cooperatively cancel an active run |
| `POST /api/v1/ai/conversations/{id}/messages` | Synchronous JSON turn endpoint (legacy/fallback) |
| `POST /api/v1/ai/telemetry/events` | Record privacy-safe Phase 08 study telemetry batch (`202 Accepted`) |

---

## Testing and Quality Checks

Run the exact CI pipeline defined in [.github/workflows/ci.yml](.github/workflows/ci.yml):

```powershell
uv run --no-sync ruff format --check src tests migrations scripts
uv run --no-sync ruff check src tests migrations scripts
uv run --no-sync pyright src tests migrations scripts
uv run --no-sync pytest -q
```

- **Unit & contract tests** run offline with HTTPX mocks and SQLite in-memory (no live LLM or Gateway required).
- **Opt-in integration tests** (skipped by default unless environment variables are provided):
  - `tests/integration/test_run_backends.py` (`AI_TEST_POSTGRES_URL`, `AI_TEST_RABBITMQ_URL`)
  - `tests/integration/test_model_streaming.py` (`AI_TEST_OLLAMA=1`)
  - `tests/integration/test_live_e2e_gateway.py` (`AI_TEST_E2E_GATEWAY_URL`, `AI_TEST_E2E_JWKS_URL`, `AI_TEST_E2E_SEED_MANIFEST`)

---

## Documentation Index

See [docs/README.md](docs/README.md) for the complete index distinguishing **Active**, **Historical**, and **Superseded** documents.

- **API & Streaming Contract:** [docs/api/run-streaming.md](docs/api/run-streaming.md)
- **System Architecture:** [docs/architecture/system-design.md](docs/architecture/system-design.md)
- **Agent Design & Conditions:** [docs/architecture/agent-design.md](docs/architecture/agent-design.md)
- **Read-Only Tool Contracts:** [docs/architecture/tool-contracts.md](docs/architecture/tool-contracts.md)
- **Research & Experiment Protocol:** [docs/research/experiment-design.md](docs/research/experiment-design.md)
- **Demo & Thesis Evidence:** [docs/testing/ai-assistant-demo-and-thesis-evidence.md](docs/testing/ai-assistant-demo-and-thesis-evidence.md)
