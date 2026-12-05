# HomeCare AI contributor instructions

The 2026-12-05 owner approval expands the product to the complete customer service lifecycle. Keep F01 acceptance, use the [lifecycle source audit](docs/discovery/lifecycle-scope-change-2026-12-05.md), and rebaseline F02–F10 without changing IDs. The prior seven-tool/request-only documents describe the first vertical slice. Each Java owner authorizes and executes its own customer action; every later material decision needs a new direct customer approval. Research writes remain gated by D-10/G1/G2.

Phase 02 is owner-approved, including Booking-owned execution, constrained actor delegation and bounded polling with durable checkpoints. Use the approved [system architecture](docs/architecture/system-design.md), [contracts](docs/architecture/integration-contracts.md) and [research readiness gate](docs/planning/core-readiness.md) when planning changes. The approval covers design. Research writes require formal D-10 reconciliation and runtime sign-off.

- Java owns domain rules, authorization, eligibility and transactions. Android sends customer approval directly to Java for the exact action. AI resumes by approved action ID using scoped identity. Credentials stay outside model context.
- Preserve Service-First intake and independent Manual operation. Fresh Manual tasks remain available during AI outages. Duplicate submission of an unresolved task requires the original Java outcome to be checked.
- Assign B/C/D using trusted application or research configuration. Share contracts, policies, data, model and accounting. C/D vary only by worker role instructions.
- Use the isolated real HomeCare backend and authoritative persisted results for the thesis. Label sandbox results as development evidence. Protect credentials and personal data and preserve reproducibility.
- Plan the smallest vertical slice, write a failing behavior check before runtime changes and verify at the affected boundary. Cite actual results. Follow the [engineering conventions](docs/engineering/conventions.md).

## Skill routing

- Use Superpowers for engineering process, design, TDD, debugging and verification.
- Apply Ponytail full to control complexity and dependencies.
- Use Spec Kit for canonical feature specifications, plans and tasks. Keep one planning and execution workflow per feature, with Superpowers checks applied within it.
- Load only applicable skills and context. Apply the ratified constitution. Feature-level Spec Kit workflows begin in Phase 07. [Constitution v1.0.0](.specify/memory/constitution.md).
