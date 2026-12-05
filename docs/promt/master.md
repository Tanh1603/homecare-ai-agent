# HomeCare AI — Full Lifecycle Rebaseline and Autonomous Implementation

## 1. Objective

Expand HomeCare AI from a service-request assistant into a complete Customer Service Lifecycle Assistant.

The previous scope of six read tools and one mutation ending at AWAITING_PROVIDER is superseded.

The AI assistant must support customers throughout the actual HomeCare service lifecycle, from initial needs to service completion and post-service care.

Compare Manual, Single Agent and Multi-Agent using equivalent business capabilities on actual HomeCare infrastructure.

This prompt authorizes the product scope expansion, documentation updates, routine implementation decisions and local feature commits. Existing security, domain authority and research readiness gates remain mandatory.

Do not restart the project or repeat completed preparation phases.

## 2. Mandatory Skills and Workflow

- Invoke Superpowers using-superpowers.
- Use brainstorming for unresolved architectural choices.
- Apply Ponytail full throughout.
- Follow AGENTS.md and the ratified constitution.
- Reuse installed Spec Kit workflows.
- Apply writing-plans to canonical Spec Kit tasks.
- Apply test-driven-development, systematic-debugging, requesting-code-review, receiving-code-review and verification-before-completion.
- Use speckit-implement as the sole implementation driver.
- Do not create duplicate specifications or implementation plans.
- Do not stop for routine intermediate approval.

## 3. Inspect Current Project

Inspect the existing repositories under C:/Projects/homecare:

- homecare-ai-agent
- homecare-api
- homecare-mobile
- homecare-web
- Shared business documentation and E2E runbooks.

Check Git status, branches, commits, existing implementations, feature specifications and acceptance evidence.

Use Graphify for navigation and dependency discovery. Verify all material findings against actual source code, tests and domain contracts.

Preserve completed features and compatible implementation.

Do not overwrite unrelated user changes.

## 4. Audit the Complete Business Lifecycle

Trace actual HomeCare behavior across Household, Provider, Booking, Commerce, Review, Notification and Media where relevant.

Cover the customer-facing lifecycle:

### Device and care

- Device registration and management.
- Device details and ownership.
- Care history.
- Warranty records and applicable warranty claims.
- Maintenance schedules.
- Symptom clarification and safe troubleshooting.

### Service discovery and request

- Service search.
- Provider qualification and coverage.
- Availability where authoritatively supported.
- Saved address and preferred time selection.
- Fixed-price, quote-required and applicable warranty branches.
- Service request creation, tracking and cancellation.

### Organization and quotation

- Organization acceptance and rejection.
- Survey or diagnosis where applicable.
- Quotation issuance and revision.
- Customer quotation review and explanation.
- Quotation acceptance and rejection.
- Expired or superseded quotations.
- Linked booking creation.

### Booking lifecycle

- Booking details and status.
- Technician assignment.
- Scheduling and rescheduling.
- Customer confirmation where required.
- Technician execution progress.
- Additional cost proposals and customer approval.
- Cancellation and no-show handling.
- Completion evidence.
- Customer acceptance, revision requests and disputes where supported.

### Payment and post-service

- Authoritative pricing and payment status.
- Existing payment initiation and authorization flow.
- Payment failure and retry.
- Service completion.
- Customer review.
- Updated care history and warranty information.
- Maintenance recommendations and notifications.

For each operation document:

- Actual controller, service and DTO.
- HTTP method and endpoint.
- Actor, ownership and permissions.
- Required inputs and preconditions.
- State transition.
- Database and event side effects.
- Manual Android or Web implementation.
- Existing tests.
- Runtime verification status.
- Required AI integration changes.

Distinguish implemented, partial, proposed, blocked and verified capabilities.

Do not invent endpoints, domain states or successful execution evidence.

Keep unrelated marketplace functionality outside the scope unless required by the service lifecycle.

## 5. Define Customer AI Capabilities

Derive the smallest complete tool registry from verified HomeCare operations.

Do not retain the arbitrary seven-tool limit.

Include applicable capabilities for:

- Device and care.
- Warranty and maintenance.
- Service and provider discovery.
- Service requests.
- Quotations.
- Booking and scheduling.
- Execution and completion.
- Payment status and authorized payment handoff.
- Review and post-service care.

Separate read tools, deferred mutation tools and trusted UI actions.

Prefer coherent business operations over one tool per low-level endpoint.

For each tool specify:

- Name and purpose.
- Typed input and output.
- Java API mapping.
- Required actor scope.
- Preconditions.
- Reference resolution.
- Validation rules.
- Error handling.
- Side effects.
- Approval requirements.
- Idempotency and recovery.
- Telemetry and acceptance tests.

Organization, Technician and Admin operations remain under their own authenticated actors.

The customer AI must not impersonate them.

Use existing notifications and authoritative status refresh to continue conversations when external actors change lifecycle state.

Do not force the customer to manually navigate every business screen.

Do not invent status updates or autonomously make customer decisions.

## 6. Standardize Agent Architecture

Preserve four experimental conditions:

A — Manual:
Existing HomeCare interface and business operations, independent of AI.

B — Single Agent:
One autonomous generalist with the complete approved customer tool registry.

C — Workflow Generalist:
Shared orchestrator and generalist workers.

D — Multi-Agent Specialist:
The same orchestrator and worker structure as C, using specialized role instructions.

Evaluate these worker responsibilities:

- Device and Care.
- Diagnostic and Safety.
- Service Recommendation.
- Service Lifecycle.
- Payment and Post-Service.

Use the smallest justified worker set. Merge responsibilities when appropriate.

Requirements:

- B/C/D have equivalent business capabilities.
- C/D differ only in worker role instructions.
- Use identical models, schemas, context projections, tool grants, policies, budgets and runtime mechanisms for C/D.
- Dynamic delegation, not mandatory execution of every worker.
- Workers remain read-only.
- Primary agents propose and resume authorized actions.
- Shared task-level usage limits include delegation, retries and resumed calls.
- Trusted server-side condition assignment.

Prefer native Pydantic AI functionality validated by S1–S3.

Do not introduce redundant agent frameworks or unnecessary workflow engines.

## 7. Standardize Domain Action Execution

Expand the approved Booking action protocol into operation-specific customer action execution across applicable Java domain services.

Reuse existing business commands.

For every supported AI mutation:

1. Resolve trusted customer and resource references.
2. Register an immutable normalized proposal.
3. Bind the proposal to actor, operation, resource version, payload digest and expiry.
4. Display canonical terms to the customer.
5. Obtain explicit authenticated customer approval directly through Java.
6. Resume execution using the approved action ID.
7. Revalidate current authorization, state and material terms.
8. Execute using the owning Java domain transaction.
9. Persist the result and relevant domain events durably.
10. Return and reconcile the authoritative result.

Preserve:

- Durable idempotency.
- Linear replacement lineage per action intent.
- No successor after successful execution.
- Authorized successful replay after expiry.
- Atomic execution and result persistence where transaction boundaries allow.
- Recoverable cross-service boundaries without claiming distributed atomicity.
- UNKNOWN outcome handling.
- Restart recovery and lease fencing.
- Reconciliation before retry or linked Manual handoff.
- Zero unauthorized or duplicate business writes.

A successful earlier lifecycle action does not prohibit a distinct legitimate later action, such as accepting a quotation after creating a request.

Each new material customer decision requires its own authorization.

Never auto-accept quotations, additional costs, payment obligations or completion decisions without the required customer authorization.

Reuse the existing trusted payment UI and provider authorization flow.

Never fabricate payment callbacks or mark payment successful without authoritative confirmation.

## 8. Standardize Project Structure

Keep one modular FastAPI service.

Use package-by-feature with minimal boundaries:

- conversation
- agents
- tools
- policy
- integrations/homecare
- actions
- persistence
- telemetry

Keep research tooling outside the normal customer request path.

Use:

- Python and uv with the existing approved pins.
- FastAPI and Uvicorn.
- Pydantic AI.
- Pydantic.
- HTTPX.
- PostgreSQL.
- SQLAlchemy and Alembic when required.
- Pytest, Ruff and Pyright.
- Existing Docker Compose and CI infrastructure.

Create modules only when needed by a feature.

No empty scaffolding, speculative abstractions, generic CRUD frameworks, redundant dependencies or duplicated Java business logic.

Python owns conversation, run, checkpoint and AI evidence state.

Java owns authoritative customer, device, service, booking, payment and review state.

## 9. Rebaseline the Roadmap

Preserve F01 and compatible completed implementation.

Update the remaining feature catalog:

### F02 — Isolated HomeCare Environment and Manual Lifecycle

- Actual isolated HomeCare services.
- Synthetic customers, organizations and technicians.
- Reproducible fixtures and reset.
- Full Manual E2E service lifecycle.
- Existing payment sandbox or supported isolated test mechanism.
- Persisted-state readback and side-effect isolation.
- S9 evidence.

### F03 — Lifecycle Scoped Identity

- Gateway authentication and delegated identity.
- Operation-specific customer permissions.
- Household, Provider, Booking and applicable additional domains.
- Issuer, signature, audience, expiry, actor and scope validation.
- Restricted workload execution.
- S4 evidence.

### F04 — Persisted Single Agent and Lifecycle Read Tools

- Owner-scoped conversations.
- Typed multi-turn messages.
- Persistence and restart.
- Autonomous tool selection.
- Complete approved lifecycle read capabilities.
- Deterministic policy and safe responses.

### F05 — Shared Orchestration and Multi-Agent

- Strong B baseline.
- C/D controlled orchestration.
- Justified specialist responsibilities.
- Dynamic delegation.
- Shared tools, budgets and telemetry.
- Manifest parity verification.

### F06 — Customer Domain Action Execution

- Service request mutations.
- Quotation decisions.
- Applicable booking and rescheduling decisions.
- Additional cost and completion decisions.
- Applicable cancellation, warranty and review operations.
- Operation-specific Java authorization and durable execution.

### F07 — Deferred Execution and Lifecycle Recovery

- Native deferred tools.
- Durable checkpoints.
- Autonomous resume after customer approval.
- External lifecycle state refresh.
- Multiple distinct authorized actions in one customer journey.
- Reconciliation, expiry, cancellation and restart recovery.

### F08 — Android Lifecycle Assistant

- Chat inside existing HomeCare Android.
- Conversation history.
- Typed selection and lifecycle cards.
- Canonical approval cards.
- Request, quotation and booking tracking.
- Additional cost and completion decisions.
- Trusted payment handoff.
- Notifications and reconnect.
- Review and post-service support.
- Manual independence and safe linked handoff.

### F09 — Lifecycle Evidence and Telemetry

- Correlated Android, AI, Gateway and Java evidence.
- Raw versus admitted tool attempts.
- Policy decisions.
- Model usage and delegation.
- Domain state and action outcomes.
- Customer interaction and timing.
- External actor waiting.
- Sanitized reproducible export.

### F10 — Research Runner and Scoring

- Versioned scenarios and fixtures.
- Trusted condition and budget assignment.
- Scripted customer and independent external actors.
- Actual HomeCare lifecycle execution.
- Deterministic scoring.
- Authoritative evidence verification.
- Missingness and failure handling.
- Study A and Study B data processing.

Split large features into independently testable vertical slices where necessary.

Use stable subfeature IDs without discarding existing traceability.

Prioritize one complete paid-repair lifecycle through quotation, booking, execution, completion and review before expanding secondary branches.

A service request ending at AWAITING_PROVIDER is not full-lifecycle acceptance.

## 10. Update Research Design

Preserve the research focus on household air-conditioner care.

Study A:
Compare B/C/D using actual HomeCare APIs and persisted outcomes.

Study B:
Compare A/B/D using the same actual Android application and backend.

Both studies are mandatory.

Include:

- Simple read scenarios.
- Multi-tool scenarios.
- Customer mutation scenarios.
- Multi-stage lifecycle scenarios.
- Complete end-to-end journeys.
- Negative, safety and recovery scenarios.

Control external Organization and Technician actions through independent authenticated test actors using equivalent predefined behavior.

Keep the external actor scripts identical across experimental conditions.

Measure separately:

- Task and full-journey completion.
- Milestone completion.
- Tool accuracy.
- Customer interactions and active task time.
- Agent processing and system latency.
- External actor waiting.
- Domain execution and verification time.
- Safety and authorization.
- Duplicate writes and recovery.
- Delegation.
- Token usage and cost.
- SUS and trust for Study B.

Preserve D-C role-specialization comparison.

Preserve Natural and Equal Budget methodology where applicable.

Reassess dataset composition, scenario-family dependence, repetitions, sample size, participant workload, power and analysis before protocol freeze.

Do not assume that Multi-Agent is superior.

Do not reuse previous run-count or sample-size assumptions without reviewing the expanded research scope.

Protect held-out ground truth from development and tuning.

## 11. Rewrite and Synchronize Documentation

Update existing canonical files rather than creating parallel documentation systems.

### Product

- docs/product/vision.md
- docs/product/mvp-scope.md
- docs/product/user-journeys.md

### Discovery and readiness

- docs/discovery/core-audit.md
- docs/discovery/api-capability-matrix.md
- Existing core-readiness.md

### Architecture

- docs/architecture/system-design.md
- docs/architecture/data-ownership.md
- docs/architecture/integration-contracts.md
- docs/architecture/agent-design.md
- docs/architecture/tool-contracts.md
- docs/architecture/action-execution.md
- Existing conversation and agent contract documents.

### Engineering

- docs/engineering/project-setup.md
- docs/engineering/conventions.md
- docs/engineering/spike-plan.md
- AGENTS.md
- .specify/memory/constitution.md
- Applicable Spec Kit templates.

### Planning

- docs/planning/feature-catalog.md
- docs/planning/implementation-roadmap.md
- docs/planning/dependency-map.md
- docs/planning/traceability-matrix.md

### Research

- docs/research/research-protocol.md
- docs/research/dataset-design.md
- docs/research/evaluation-metrics.md
- docs/research/experiment-design.md
- docs/research/analysis-plan.md

### Delivery guides

- HomeCare_AI_Feature_Playbook.md
- HomeCare_AI_Agent_Prompts_EN.md
- README.md

Discover actual paths before editing.

Record superseded decisions, scope changes and affected feature evidence.

Preserve historical acceptance evidence.

Amend constitution through its required governance procedure. Do not silently weaken existing principles.

Retain one authoritative source per decision.

Verify internal links, terminology, dependency graph, API mappings and traceability.

Trace:

Customer journey → business operation → API → tool → feature → acceptance test → research metric → evidence.

Commit the coherent documentation rebaseline separately:

docs(scope): expand HomeCare AI to full service lifecycle

## 12. Start Implementation Immediately

After the documentation rebaseline, continue directly into eligible implementation.

Do not stop merely because the documentation is complete.

For each next unblocked feature or vertical slice:

1. Inspect existing code and dependencies.
2. Execute applicable authorized prerequisite spikes.
3. Run Spec Kit specify and clarify if materially necessary.
4. Run plan, checklist, tasks and analyze.
5. Resolve consistency findings.
6. Implement through speckit-implement.
7. Apply RED → GREEN → REFACTOR.
8. Run applicable lint, format, type, unit, integration and E2E tests.
9. Debug failures and fix root causes.
10. Repeat verification until applicable checks pass.
11. Review correctness, security, reliability and unnecessary complexity.
12. Fix review findings and run fresh final checks.
13. Update feature evidence, task status and documentation.
14. Commit the complete feature or approved vertical slice.
15. Continue with the next unblocked item.

Do not generate all feature specifications upfront.

Reuse completed work.

Prefer the dependency-driven delivery order and a working vertical lifecycle over isolated scaffolding.

Complete the actual Manual, Single Agent and Multi-Agent lifecycle before claiming product readiness.

## 13. Git and Acceptance Policy

Local feature commits are authorized.

Use one atomic commit per accepted feature or independently accepted vertical slice per affected repository.

Format:

feat(scope): Fxx deliver concise outcome

For cross-repository features, record related commit SHAs.

Never commit secrets, real customer data, generated caches or unrelated user changes.

Do not use destructive Git operations.

Do not push without existing explicit authorization.

Never mark a feature accepted using mock-only evidence when actual integration is required.

If integration remains blocked, distinguish local implementation from full acceptance.

## 14. Environment and Safety

Build or reuse the verified dedicated isolated HomeCare research environment.

Use separate identities, databases, queues, networks, volumes and external side effects.

Use existing free LLM models for engineering validation.

Spending cap: USD 0. No paid fallback.

Keep credentials in process environment or approved secret storage.

Never expose credentials to models, logs or commits.

No production writes, real payments or unauthorized infrastructure operations.

Preserve formal D-10 reconciliation and applicable domain-owner authorization.

Research writes remain disabled until G1/G2 pass.

Controlled engineering tests may execute only under applicable authorization against the isolated disposable target.

Do not run held-out experiments or collect participant data before pilot acceptance, ethics clearance and G3 protocol freeze.

## 15. Blockers and Reporting

Do not stop for routine technical decisions.

When blocked by missing credentials, domain authority, material constitutional decisions, infrastructure or external permissions:

- Record the exact blocker.
- Preserve the affected gate.
- Continue independent eligible work.

After each completed feature report:

- Feature ID and delivered capabilities.
- Changed repositories and files.
- Tests and actual evidence.
- Bugs found and fixed.
- Acceptance status.
- Commit SHA.
- Remaining blockers.
- Next feature.

Start now with current-state inspection, lifecycle audit, documentation rebaseline and the next unblocked implementation slice.

Do not return only a proposal or another roadmap. Execute the authorized work.