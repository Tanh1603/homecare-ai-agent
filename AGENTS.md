# HomeCare AI contributor instructions

The 2026-12-05 owner approval expands the product to the complete customer service lifecycle. Keep F01 acceptance, use the [lifecycle source audit](docs/discovery/lifecycle-scope-change-2026-12-05.md), and rebaseline F02–F10 without changing IDs. The prior seven-tool/request-only documents describe the first vertical slice. Each Java owner authorizes and executes its own customer action; every later material decision needs a new direct customer approval. Research writes remain gated by D-10/G1/G2.

Phase 02 is owner-approved, including Booking-owned execution, constrained actor delegation and bounded polling with durable checkpoints. Use the approved [system architecture](docs/architecture/system-design.md), [contracts](docs/architecture/integration-contracts.md) and [research readiness gate](docs/planning/core-readiness.md) when planning changes. The approval covers design. Research writes require formal D-10 reconciliation and runtime sign-off.

- Java owns domain rules, authorization, eligibility and transactions. Android sends customer approval directly to Java for the exact action. AI resumes by approved action ID using scoped identity. Credentials stay outside model context.
- Preserve Service-First intake and independent Manual operation. Fresh Manual tasks remain available during AI outages. Duplicate submission of an unresolved task requires the original Java outcome to be checked.
- Run the fixed production `multi_agent_1x3` architecture (1 Orchestrator + 3 Specialist Agents). Share contracts, policies, data, model, and accounting; evaluate one formal usability study (`MANUAL` vs `AI_ASSISTED`).
- Use the isolated real HomeCare backend and authoritative persisted results for the thesis. Label sandbox results as development evidence. Protect credentials and personal data and preserve reproducibility.
- Plan the smallest vertical slice, write a failing behavior check before runtime changes and verify at the affected boundary. Cite actual results. Follow the [engineering conventions](docs/engineering/conventions.md).

## Skill routing

- Use Superpowers for engineering process, design, TDD, debugging and verification.
- Apply Ponytail full to control complexity and dependencies.
- Use Spec Kit for canonical feature specifications, plans and tasks. Keep one planning and execution workflow per feature, with Superpowers checks applied within it.
- Load only applicable skills and context. Apply the ratified constitution. Feature-level Spec Kit workflows begin in Phase 07. [Constitution v1.0.0](.specify/memory/constitution.md).

## Engineering principles (SOLID, KISS, DRY, YAGNI)

### SOLID
- **Single Responsibility (S)**: Separate FastAPI HTTP/SSE routers, run/worker orchestration, Pydantic AI agents/prompts, Java API tool adapters (HTTPX), deterministic policy guards, and storage repositories (PostgreSQL, Redis Streams, RabbitMQ). Never place domain mutations or raw SQL inside routers or prompt builders.
- **Open/Closed (O)**: Keep shared runtime, tools, policies, data contracts, and accounting invariant across the fixed `multi_agent_1x3` specialists; vary specialist behavior strictly through typed tool grants and instruction specs.
- **Liskov Substitution (L)**: Typed Pydantic request/response/tool contracts and test fakes must preserve real error, timeout, and denial semantics at HTTP and model boundaries.
- **Interface Segregation (I)**: Pass minimal scoped dependencies and sanitized context to each tool and agent. Never expose raw credentials, full JWT claims, or unrelated clients to model context.
- **Dependency Inversion (D)**: Use FastAPI dependency injection and typed adapter boundaries for Java APIs, PostgreSQL, Redis, and RabbitMQ. Never access HomeCare Java service databases directly.

### KISS
- Place deterministic validation and policy checks ahead of model invocation and again before any external side effect.
- Prefer native FastAPI, Pydantic v2, Pydantic AI tools, HTTPX timeouts, PostgreSQL transactions, Redis Streams, and RabbitMQ primitives over custom orchestration frameworks.
- Keep one shared execution pipeline for `POST /messages` and async run/streaming workers; never maintain two diverging copies of business or AI logic.

### DRY
- Centralize ReplyPlan validation, verified-evidence checks, run lifecycle state transitions (`QUEUED -> RUNNING -> STREAMING -> COMPLETED|FAILED|CANCELLED`), PII/credential redaction, and Java error mapping.
- Reuse the same application codebase and image for API and worker entrypoints rather than duplicating code or repositories.

### YAGNI
- Do not build a general-purpose workflow engine, custom messaging framework, or redundant direct POST SSE endpoint when run-based `POST /runs` + `GET /runs/{run_id}/stream` covers streaming and replay.
- Do not fabricate fallback answers or unverified business facts when Java evidence is unavailable; return an explicit grounded failure/denial.

## Anti-regression guardrails (do not repeat past bugs)

- **Java domain ownership & auth**: Java owns domain rules, authorization, eligibility, and transactions. AI credentials must never execute Manual-only writes or self-approve customer decisions. Keep tokens, secrets, and raw personal contact details out of model context, logs, and traces.
- **Run & streaming correctness**: Enforce idempotency keys and atomic state transitions on `POST /runs`. `GET /runs/{run_id}/stream` must only subscribe/replay from Redis Streams and must never re-trigger generation or repeat tool calls.
- **At-least-once RabbitMQ safety**: Acknowledge messages only after durable run state or an explicit retry/DLQ decision is persisted. Prevent concurrent worker execution of the same run and prevent duplicate assistant messages on redelivery.
- **Bounded execution & recovery**: Bound worker concurrency, prefetch, HTTPX timeouts, polling leases, and retries; ensure abandoned runs recover or fail explicitly after worker crashes.
- **Verification discipline**: Capture a failing behavior check before runtime edits and rerun affected `pytest` / `ruff` checks from `homecare-ai-agent/`, covering denials, retries, and ambiguous/timeout outcomes.

## Retry and replay regression checks

- For an authorized backend tool call, keep the same operation identity across worker retries. If a response is lost, reconcile with the owning service before retrying a write. Never create a fresh order, payment attempt or booking solely because the first call timed out.
- Recheck conversation ownership and authorization on reconnect, replay and cancellation. Scope the replay cursor to the requested run. A reconnect must not replay a tool side effect or create another assistant message.
- Test two workers receiving one job, lease expiry followed by a late result, cancellation racing completion and reconnect after partial output. Assert one durable terminal outcome and verify the number of tool calls and persisted messages.
