# HomeCare AI — Cấu trúc đích và giải thích code từ đầu

## 1. Nguyên tắc

Manual độc lập với AI. B = Single Agent. C = Workflow Generalist. D = Multi-Agent Specialist. C/D dùng chung factory, model, worker names, granted tools, output schema, runtime, usage controls; chỉ nội dung role instructions khác. B có cùng business capabilities, không bắt buộc delegation. Một agent là một configuration của LLM + instruction + tools, không phải process, model server hay DB riêng. `get_my_devices` là business tool chứ không phải agent. Không thêm LangChain, CrewAI, MCP server, vector DB, workflow engine, Redis client hay Kafka chỉ vì kiến trúc có nhiều agent. Mỗi Java owner vẫn làm đúng domain rules và transaction.

## 2. Cây folder đích (không scaffold ngay)

```text
homecare-ai-agent/
├── .agents/skills/             # Spec Kit, khi cài vào repo
├── .specify/                   # Constitution + templates
├── .github/workflows/ci.yml    # locked install, Ruff, Pyright, pytest
├── docs/
│   ├── product/                # scope, journeys
│   ├── architecture/           # contracts, ownership, decisions
│   ├── discovery/              # actual API audit
│   ├── engineering/            # environment, spikes
│   ├── planning/               # feature roadmap, traceability
│   └── research/               # protocol, dataset, metrics, analysis
├── specs/                      # one spec/plan/tasks per feature
├── src/homecare_ai/
│   ├── main.py                 # FastAPI, lifespan, routers
│   ├── config.py               # settings, model config and gates
│   ├── security.py             # F03 JWT, issuer/scope, actor binding
│   ├── main.py                 # FastAPI health/readiness and lifespan
│   ├── config.py               # typed environment settings and safety gates
│   ├── database.py             # shared AI database engine/session factory
│   ├── observability.py        # request correlation scope
│   ├── agents/
│   │   ├── model.py            # one model factory
│   │   ├── context.py          # trusted per-run clients, references and evidence
│   │   ├── runtime.py          # shared B/C/D runtime and usage budget
│   │   └── outputs.py          # structured plans and deterministic rendering
│   ├── conversation/
│   │   ├── service.py          # claim → run → persist → render
│   │   ├── schemas.py          # conversation and turn contracts
│   │   └── repository.py       # SQLAlchemy owner-scoped queries/CAS
│   ├── tools/
│   │   ├── toolsets.py         # native Pydantic AI FunctionToolset registries
│   │   ├── references.py       # run-local actor-bound opaque references
│   │   ├── evidence.py         # bounded model-safe read evidence
│   │   └── {household,provider,booking,review}.py
│   └── clients/homecare/       # fixed Java REST paths and bounded HTTPX transport
├── migrations/                 # AI DB only
├── research/                   # outside customer runtime; F10
│   ├── configs/                # model, condition, budgets and manifest
│   ├── datasets/dev/           # synthetic dev cases (no held-out)
│   ├── fixtures/               # actual isolated target provisioning
│   ├── runner.py               # actual paired scenario runner
│   ├── scripted_customer.py    # independent approval with customer identity
│   ├── scripted_external_actors.py # organization/technician
│   ├── scorer.py               # deterministic ground truth and readback
│   └── analysis.py             # study-specific statistics
├── scripts/                    # operator/dev commands
├── spikes/                     # S1–S9 evidence
├── tests/                      # unit; integration and E2E as needed
├── .env.example
├── .gitignore
├── .python-version
├── pyproject.toml
├── uv.lock                      # generate after real dependency resolution
├── alembic.ini
├── Dockerfile                   # when F02 requires container
├── AGENTS.md
└── README.md
```

One authoritative config. Keep the verified Gateway and Java action contracts as gates; do not add placeholder auth, conversation routers or action packages. Research write readiness remains subject to D-10/G1/G2.

## 3. Code hiện có và trách nhiệm

| File | Logic |
|---|---|
| `config.py` | `Settings`, validates URL, required model, remote gate, token limits, fail closed research writes. |
| `agents/model.py` | `create_model(settings, client)`: OpenAI-compatible Chat Completions, explicit SDK client, no SDK retries, no fallback; model name outside Python. |
| `clients/homecare/*` | fixed Java read routes, shared HTTPX transport, request bounds and Gateway envelope/error mapping; no Agent/tool imports. |
| `tools/*` | native async model-facing tools validate arguments, resolve run-local refs, call typed clients, and project bounded safe evidence. |
| `agents/outputs.py` | `ReplyPlan` and deterministic rendering from evidence; never claim business success without evidence. |
| `agents/context.py` | trusted per-run dependencies and bounded evidence store; actor identity is supplied outside model arguments. |
| `tools/toolsets.py` | shared native `FunctionToolset`s; B/C/D share the complete read registry, workers receive constrained subsets. |
| `agents/runtime.py` | `base_agent`, `build_agent`, `run_turn`; B/C/D model and instructions, worker delegation, shared `RunUsage`, request/token/tool limits, timeout. |
| `conversation/repository.py` | `create`, `claim`, `finish`: owner boundary, optimistic version/CAS, unique message ID, replay, one active turn. |
| `main.py` | `/health` and `/ready`; no public conversation API before verified Gateway scope. |
| `migrations/` | versioned DDL for conversations and turns. |

### 3.1. Runtime logic

```python
# Excerpt from agents/runtime.py (see source for full signature)
result = await device.run(
    question[:4000],
    deps=ctx.deps,
    usage=ctx.usage,
    usage_limits=limits(s),
)
return result.output
```

Worker cannot write; it returns a validated plan. Parent can use worker evidence or call a direct read. Tool `sequential=True` prevents overlapping delegated runs sharing usage counters. Cap behavior must be verified on installed Pydantic AI; parent invocation accounting may occur after nested calls, token usage is measured after model calls, and current limits are per run rather than task-wide across restarts. F07/F09 must persist remaining task budget, capture every request, retries, output and late reconciliation. Model output is structured, not a free-text response containing unverified prices or dates. Current renderer deliberately limits the conversation to known read evidence/clarification/safety/unavailable; rich diagnostic recommendations and typed UI selections remain separate features.

```mermaid
flowchart TD
  Q[Customer text] --> V[Owner + version + message id claim]
  V --> M{Trusted condition}
  M -->|B| B[Single generalist]
  M -->|C or D| O[Shared orchestrator]
  O --> W1[Device worker]
  O --> W2[Lifecycle worker]
  O --> T[Same read tool registry]
  B --> T
  W1 --> T
  W2 --> T
  T --> J[Scoped Java REST]
  J --> E[Typed evidence refs]
  E --> R[Structured reply validator]
  R --> P[Persist response + usage]
```

The current runtime registers fifteen read functions. D specializes in device/care/warranty and service request/booking; C uses the same worker tool grants with generalist instructions. The primary B/C/D registry stays equivalent. Diagnostic safety reasoning and recommendation policy still need a separately specified feature before study acceptance.

### 3.2. REST read contract and tools

Model never supplies arbitrary endpoint, credential, Java UUID or owner. `HomeCareContext` is created for one trusted run; tools resolve actor-bound opaque references and project bounded evidence. Java still verifies resource ownership. Status differentiates `OK`, `EMPTY`, `INVALID`, `INACCESSIBLE`, `REAUTH_REQUIRED` and `UNAVAILABLE`. A page without items is not proof that the entire dataset is empty. A warranty record is not claim acceptance. A HomeCare payment ledger is not bank verification. Source DTO and route assumptions were audited against Java source; no live Gateway integration has been verified.

| Native tool | REST path relative to `/api/v1` | Status |
|---|---|---|
| `get_my_devices`, `get_device_details`, `get_care_history`, `check_warranty` | Household devices, care history, warranties | Mock transport and opaque projection unit tests |
| `search_services`, `find_eligible_providers` | Published catalog and confirmed-area eligibility | Source-audited paths; no live Gateway verification |
| `list_service_requests`, `get_service_request`, `list_quotations`, `list_revised_quotations` | Requests and quotation versions | Source-audited paths; no live Gateway verification |
| `list_bookings`, `get_booking`, `get_payment_summary` | Booking progress and recorded payment evidence | Source-audited paths; no live Gateway verification |
| `check_review_eligibility`, `get_service_review` | Java-owned review status and persisted review | Source-audited paths; no live Gateway verification |

Eligibility requires a trusted confirmed area and does not mean technician availability. Quotation totals stay Java-authored. Do not expose Booking payment mutation; recorded payment is not bank-verified. All approved read capabilities are shared B/C/D. No tool creates or mutates business records.

### 3.3. Conversation persistence

`conversations` owns `id, owner, mode, version, busy`; `turns` owns `conversation_id, message_id, version, prompt, reply, usage, status` and the native Pydantic AI message-history delta. `claim` checks owner and replay before checking version, reserves one turn atomically with CAS, loads recent completed message deltas, and persists RUNNING. `finish` records the result, usage and native serialized messages and releases the claim atomically. Duplicate exact message returns the stored result; changed content/version and concurrent turns are rejected. Reference maps remain run-local; a later turn must fetch fresh Java evidence and references.

**Known ceiling:** a process crash after claim leaves a busy RUNNING row. This reference build refuses to start another turn; it does not implement lease expiration, recovery or fencing. F07 needs a proper durable run/checkpoint service, and a safe read-only stale-run recovery policy. Do not manually clear a pending write or retry an unknown Java outcome. For native deferred tools, persist native message history (`ModelMessagesTypeAdapter`), tool call ID, stable registration key, Java action ID, task usage and state before waiting. Visible history alone is not enough for deferred resume.

Future owner-scoped conversation REST API (design, not implemented): POST `/api/v1/ai/conversations`; GET `/api/v1/ai/conversations/{id}`; POST `/{id}/messages` with client message ID + expected version and Text/Selection/Control; GET `/{id}/runs/{runId}`. Gateway verifies identity and routes; FastAPI must revalidate scoped ingress and owner binding. Return bounded synchronous results or 202 + durable run reference; no long-held request while organization/customer is waiting. Use existing notifications and authoritative status refresh, no fake push status.

### 3.4. Action protocol — full lifecycle, not a simulation

No `actions/` package is present yet. Implementation requires verified Java contracts for proposal registration, direct customer decision, status, close, execution and reconciliation under scoped identities. No speculative endpoints or business success paths are implemented.

```mermaid
sequenceDiagram
  participant U as Customer Android
  participant AI as Python primary
  participant J as Owning Java service
  AI->>AI: Persist stable registration key and normalized proposal
  AI->>J: Register proposal with scoped workload identity
  J-->>AI: Canonical action ID, digest, expiry
  AI->>AI: Persist Java ID before display
  AI-->>U: Pending approval reference
  U->>J: Authenticated approve/reject exact canonical terms
  AI->>J: Authoritative status refresh
  alt approved and not uncertain and authorized
    AI->>J: Execute approved action ID
    J->>J: Revalidate and atomic domain result + durable action outcome
    J-->>AI: Result or response lost
  end
  AI->>J: Reconcile original action ID if unknown
  AI-->>U: Authoritative outcome or explicitly unresolved
```

Separate action per distinct customer decision. If proposal changes, supersede safely and request fresh approval; no successor after successful intent. Successful replay allowed after expiry when authorized. If response lost, stale APPROVED is not proof action did not execute. Do not repeat registration with new key, create a duplicate or hand off linked Manual until original outcome resolved. Fresh unrelated Manual flow remains available while AI down. A new legitimate later quotation acceptance is not blocked by prior successful request creation. Java remains transaction owner for Booking, Household, Review, etc.; no distributed atomicity claim. Organization/Technician transitions use their own authenticated actors. No auto payment, customer approval via trusted UI only. Research write gates G1/G2 (including D-10) and G3 protocol freeze remain separate.

### 3.5. Target business coverage

Primary paid repair path: device/maintenance/warranty context → safe symptom clarification → actual catalog/provider selection → request → organization accepts/rejects → survey/quotation as required → customer approves/rejects quote → booking → technician performs work → additional costs/revisions as applicable → customer completion acceptance → payment mechanism/authoritative ledger status → review → care history. This is a goal, not universal Java state sequence. Fixed-price and warranty branches require their own fixtures and eligibility tests. Expand cancellation, rescheduling, revised quotation, dispute and completion with existing supported contracts. Customer AI cannot assign technician, submit technician evidence, complete work on technician's behalf or record organization payment.

## 4. Feature order and acceptance

| Feature | Deliverable | Essential acceptance |
|---|---|---|
| F01 | Fresh Python/uv project, settings/health, CI | locked exact interpreter, tests/lint/type/CI |
| F02/S9 | isolated actual HomeCare, synthetic identities, reset, Manual E2E | complete service through review, persisted readback, no cross-run leak |
| F03/S4 | scoped issuer/actor and Gateway grants | deny wrong signature/issuer/aud/scope/foreign actor and approval by AI |
| F04 | B persisted conversation and read tools | actual authorized API reads, clarification and duplicate/stale/restart checks |
| F05/S1–3 | shared C/D orchestrator with role instructions only change | native tools, structured output, delegation usage and parity |
| F06/S5/S7 | owning Java action contract(s) | authenticated direct customer approval, immutable proposal, atomic result, concurrency, durable replay |
| F07/S2/S6/S8 | native deferred checkpoints, resume, status and recovery | process restart, lost response, original IDs, unknown handling, task budget |
| F08 | Android lifecycle UI | all supported customer decisions, same Manual functionality, safe handoff |
| F09 | evidence + telemetry | correlation Android/AI/Java, active/wait timings, no PII leaks |
| F10 | actual research runner and scorer | real persisted outcomes, reset and deterministic scoring, both studies |

Read-only/local work can proceed while F02/F03 runtime gates are pending. Never call local fixture passes actual acceptance. Telemetry added with each owning feature, not postponed until F09. Study A B/C/D on actual isolated HomeCare; Study B A/B/D in same Android/backend. Fix model and conditions across paired comparisons. Separate customer active time, inference, Java execution, external wait; recalibrate counts and power after pilot. Prior intake-only sample sizes no longer final. No claims that D beats C until evidence.

## 5. Prompt to continue in a new repository (EN)

```text
Build HomeCare AI from scratch using the supplied greenfield reference and architecture guide. Do not clone or overwrite the old AI repository. Preserve business logic and actual HomeCare authority, not old scaffolding.

Use Superpowers, Ponytail full and Spec Kit. Resolve and lock Python/Pydantic AI dependencies. Run native FunctionModel tests and local Ollama S1 smoke with synthetic data and zero API spend. Fix failures; do not mark skipped tests as passing.

Use the existing model-agnostic Settings and one provider factory. Keep B/C/D equivalent business tools and C/D role-instruction-only contrast. Add no speculative abstraction. Verify actual Java DTOs and scoped identity before exposing customer chat. Build isolated Manual E2E F02, scoped identity F03, persisted full read tools F04, C/D F05, Java domain-owned actions F06, durable deferred resume F07, Android F08, correlated evidence F09 and actual research runner F10. Prioritize the complete paid-repair lifecycle through quote, booking, completion, payment evidence and review. Add supported fixed-price and warranty branches afterward.

For each eligible vertical slice: specify, plan, failing tests, implement, debug, fix, review, fresh verification and atomic local commit. Keep canonical Spec Kit artifacts and evidence. Do not invent Java endpoints, approval, success or research data. Respect D-10, scoped identity, isolated engineering authorization, G1/G2/G3, privacy and ethics. Continue eligible independent work when blocked. Do not push without explicit authorization.
```

## 6. References for framework API

- Pydantic AI OpenAI-compatible models: https://ai.pydantic.dev/models/openai/
- Pydantic AI Ollama: https://ai.pydantic.dev/models/ollama/
- Delegation and shared usage: https://ai.pydantic.dev/multi-agent-applications/
- Native test model: https://ai.pydantic.dev/testing/
- Sequential tools: https://ai.pydantic.dev/tools-advanced/
