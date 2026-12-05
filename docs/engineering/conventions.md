# Engineering conventions

For the approved lifecycle scope, keep one canonical Spec Kit spec/plan/tasks set per feature and implement minimal independently verifiable slices. Use source-backed Java ownership, direct customer decisions, TDD and fresh affected-boundary evidence. Do not use request-only success as a lifecycle readiness claim or run research writes before G1/G2.

## Runtime and verification

Prefer typed request, response and tool contracts at I/O boundaries. Reuse FastAPI dependency injection, Pydantic validation, Pydantic AI's native tools, HTTPX timeouts and PostgreSQL constraints. Place deterministic policy ahead of the model and again before side effects. Use one shared runtime with a trusted config value for B/C/D. Verify the C/D manifests differ only in worker role instructions. Checkpoint before proposal registration and use stable keys. Use bounded polling with persisted leases. Keep raw claims and contact details out of model context, logs and exported traces.

For each approved slice, capture a failing behavior check, implement the smallest change and rerun affected checks. Use fakes at model and HTTP boundaries for unit tests, disposable PostgreSQL for transaction/restart evidence and isolated HomeCare for research integration. Include denial, retries and ambiguous outcomes where relevant. Attach actual command results and evidence IDs to any readiness claim.

## Constitution review evidence

Spec Kit is initialized locally. The table maps the constitution ratified on 2026-12-02 to review evidence. [Constitution v1.0.0](../../.specify/memory/constitution.md) · [Approved execution boundary](../architecture/decisions/architecture-directions.md) · [Research scope](../product/mvp-scope.md).

| Principle | Required review evidence |
| --- | --- |
| 1. Java domain ownership | Identify the Java service that owns each rule, mutation and transaction. AI accesses domain data through approved APIs. |
| 2. Customer-authorized execution | Show agent-selected tools, exact-payload customer approval in Java and autonomous approved-ID resumption. Verify the client only supplies input, selection and approval, then test replay and modification. |
| 3. Scoped deterministic authorization | Test JWT signature, trusted issuer, audience, expiry, operation scope and actor binding at the authority. Verify AI credentials cannot call Manual writes or decide approval. |
| 4. Service-First and Manual independence | Verify an optional device and fresh Manual intake with AI offline. |
| 5. Shared B/C/D contracts | Compare tools, policies, runtime contracts and budget instrumentation across conditions. |
| 6. Controlled C/D delta | Compare trusted condition manifests and permit only worker instruction differences. |
| 7. Actual HomeCare outcomes | Link study results to Java APIs and authorized persisted-state evidence. |
| 8. Research reproducibility | Record fixture/hash, condition, versions and reset evidence. Isolate storage, queues and external effects. |
| 9. Test-driven verification | Record failing and passing behavior checks and integration results before claiming readiness. |
| 10. Minimal vertical slices | Identify the next customer or evidence outcome. Justify each dependency and abstraction against native facilities. |
| 11. Privacy and safety | Test deterministic safety and redaction. Restrict credentials, identity links and data retention. |
| 12. D-10 and readiness | Require formal D-10 reconciliation and documented runtime acceptance before enabling research writes. |

Require specs, plans and review evidence to cite applicable principles. Amend through the installed constitution workflow with owner approval, versioned rationale and recorded impact. Resolve contradictions with core HomeCare rules through their owners.
