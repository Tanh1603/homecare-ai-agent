# Phase 02 architecture decisions

**Approved inputs.** Phase 01 is approved. The owner selected Android, actual isolated HomeCare integration, the B/C/D controls and customer-authorized, agent-triggered, Java-executed requests. Formal D-10 reconciliation is mandatory before research writes. This record does not amend the core Decision Register. **Status of the following design choices: proposed for owner approval.**

| Decision | Alternatives and consequence |
| --- | --- |
| One FastAPI/Pydantic AI service with logical conversation, agent, tool/policy and persistence boundaries | Independently deployed specialists add routing, failure and measurement differences. In-process workers keep one operational boundary and shared budget. |
| Hybrid orchestration with one deterministic policy layer and identical C/D delegation | A fixed pipeline is simpler to replay but would force steps that autonomous routing may skip. Separate C/D pipelines would confound specialization. Use shared runtime manifests with a worker-prompt-only delta. |
| One AI-owned PostgreSQL store for durable turn checkpoints | In-memory sessions simplify development but lose pending invocations on restart. Reuse research PostgreSQL infrastructure with separate ownership and access. |
| Booking-owned action executor and ledger | A standalone executor needs cross-service consistency between its ledger and Booking. Co-locate the claim and result with the existing domain command. Extend only missing eligibility and authorization checks. |
| HTTP request/reply with bounded polling and server-side recovery | Push or callbacks can lower notification latency but need durable delivery, replay and reconnect handling. Poll Java for decision/outcome and recover persisted AI runs. Tune intervals and deadlines using pilot measurements. |
| Sandbox for development, real isolated backend for both studies | Mocks permit deterministic fault injection. Actual API and persisted-state evidence is required for thesis claims. Reuse the same application interface and contracts in each environment, with separate credentials and explicit environment labels. |

**Open owner decisions.** Approve Booking placement, constrained delegation and polling as design choices. Assign domain/platform owners to settle credential issuance, eligibility freshness and formal D-10 reconciliation before writes. Research owner sets retention, pilot limits and human-review capacity before data collection. Production deployment is deferred. [Contracts](../integration-contracts.md) · [Ownership](../data-ownership.md) · [System design](../system-design.md).
