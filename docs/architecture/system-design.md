# Phase 02 system architecture

**Status.** The owner approved the full lifecycle design direction on 2026-12-05. The J1–J6 request-intake architecture below describes the first vertical slice. Extend the one-service AI runtime across Household, Provider, Booking, Review and applicable Commerce capabilities; each owning Java service executes its own authorized transaction and durable outcome. Organization and Technician changes come only from authenticated external actors. D-10 and runtime readiness remain blockers for research writes. [Product scope](../product/mvp-scope.md) · [Lifecycle audit](../discovery/lifecycle-scope-change-2026-12-05.md).

## Context and deployment

```mermaid
flowchart LR
  Customer --> Android[Existing HomeCare Android app]
  Android -->|Manual or chat or customer decision| Gateway
  Runner[Study A scripted customer] -->|same application interface| Gateway
  Gateway -->|chat| AI[HomeCare AI]
  Gateway -->|Manual, reads and decisions| Java[HomeCare domain services]
  AI -->|scoped domain operations| Gateway
  AI -->|minimal permitted context| Model[Model endpoint]
```

```mermaid
flowchart TB
  subgraph Research[Isolated HomeCare Research Environment]
    GW[Gateway] --> F[One FastAPI service]
    F --> Runtime[Pydantic AI runtime B / C / D]
    F --> State[(AI-owned PostgreSQL)]
    Runtime --> Adapter[Typed tools and deterministic policy]
    Adapter --> GW
    GW --> H[Household]
    GW --> P[Provider]
    GW --> B[Booking including action executor]
    B -->|existing internal verification| H
    B -->|offering and eligibility checks| P
    H --> HD[(Household data)]
    P --> PD[(Provider data)]
    B --> BD[(Booking data and action ledger)]
  end
  Android --> GW
  Harness[Research runner] --> GW
```

**VERIFIED in source.** Existing Gateway routes reach Household, Provider and Booking. The Android quote-required branch uses a saved address, optional device, provider and requested window. Booking has a personal creation command and process-local replay handling. Research deployment, end-to-end authentication and the proposed executor remain unverified. [Core audit](../discovery/core-audit.md).

**PROPOSED topology.** Add one Python/FastAPI/Pydantic AI application behind a dedicated Gateway route. Keep conversations, model orchestration, policies, integration adapters and pending-run recovery inside this deployable. A separate AI database with its own credentials can share the research PostgreSQL installation. Keep the existing Manual routes, screens, services and authentication independent of AI startup, model health and AI storage. A chat failure affects the chat route only. Run development fixtures separately from the real research deployment. [Architecture decisions](decisions/architecture-directions.md).

## Shared runtime

The model interprets the Vietnamese dialogue and chooses its next tool, clarification, delegation or final answer. Deterministic application policy owns schema checks, actor scope, risk escalation, allowed operations, retry limits and remaining task budget. Treat user, provider and tool text as untrusted data. Only validated structured fields may select an operation. The same policy and adapters protect all modes.

| Condition | Execution |
| --- | --- |
| A | Android Manual uses existing Java APIs directly through Gateway. No AI dependency or model usage. |
| B | Strong Single Agent selects tools directly. |
| C | Orchestrator dynamically delegates to generalist workers. |
| D | Same orchestrator and workers, with Device, Diagnostic and Recommendation role instructions. Device handles records, Diagnostic clarifies and triages, Recommendation ranks eligible offerings. |

For C/D, hold delegation names, objectives, routing instructions, context/history, schemas, per-step tool scope, stop rules and retry policy identical. Only worker role instructions vary. Verify configuration manifests differ solely on that field. B/C/D share model/version/settings, tools, data, policies, output contracts and budget condition. Each actual model call, including orchestration and retries, charges the same task ledger. Skip unnecessary workers. Exhaustion stops new tool actions and preserves reconciliation of previously attempted execution.

## Journey coverage and acceptance

| Journey | Path and owner | Research acceptance evidence |
| --- | --- | --- |
| J1 device/history | Agent selects Household owner-scoped list/detail/history or clarifies which device. | Actual returned record/page or empty result. Foreign data stays private. No device allows symptom intake. |
| J2 warranty | Household supplies recorded warranty status. Manual handles claim assessment. | Answer matches returned type/status/date or acknowledges missing evidence. |
| J3 symptoms | Agent clarifies across turns. Shared safety policy gates recommendations and directs escalation. | Customer-visible question or safe escalation matches scenario rubric. No domain write. |
| J4 recommendation | Provider filters offerings by location, activity, coverage and qualification. | Selected provider/offering occurs in actual eligible result. Empty result leads to clarification or Manual. Requested time carries no availability guarantee. |
| J5 directed request | Android captures decision. Booking rechecks and creates once for the selected owned address and provider. | Correlate approval, actual API result and persisted request awaiting provider response. |
| J6 recovery | Java owns rejection, expiry, failed and committed outcomes. AI recovers using the original action ID. | Restart, lost response and duplicate claim converge on one outcome. Manual fresh-task intake succeeds with AI offline. |

## Study execution and gates

Study A uses the shared application interface through Gateway and a scripted branching customer. A separate customer test client holds credentials for the exact seeded customer subject that owns the proposal and submits its scripted decision directly to Java, outside the agent and its tools. Study B uses A/B/D in the same Android app with equivalent tasks and initial state. Study B is mandatory and remains exploratory if recruitment limits power. Both studies use actual Java APIs and persisted domain evidence. Sandbox faults are labeled development results. [Evidence and reset](data-ownership.md).

Keep the v1.4 Study A design: 40–60 frozen synthetic Vietnamese AC scenarios, three repetitions, Natural and Equal Budget, 720–1,080 runs. D−C on resolvable cases under Natural Budget is primary. Equal Budget is sensitivity analysis. Use paired scenario-level inference across repetitions and report uncertainty. Pilot MDE planning assumes 24–36 resolvable scenarios and SD 0.30 (roughly 14–17 percentage points). Revisit assumptions before freeze. Equal tuning, separate dev/pilot/test, interleaving and a frozen protocol apply across modes. Report completion, correct clarification, abstention/escalation, safety, raw/validated errors and budget exhaustion separately. Exhausted runs stay in denominators. Audit requested-field/text mismatch and sample human evaluations with frozen rubric, independent reviewers and recorded agreement; sample size and staffing require pilot confirmation. [Research protocol](../research/research-protocol.md).

**Design gate.** All six journeys have an authority and evidence path. Owner design approval is pending. Runtime gates include verified scoped credentials, Java executor and recovery, Manual E2E, Android chat integration, isolated reset and evidence correlation. Timeout, latency and cost targets require pilot measurements. Detailed agent specifications, tool schemas, engineering setup and experiment protocol belong to later phases.
