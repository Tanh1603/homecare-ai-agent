# Phase 04 agent design

**2026-12-05 lifecycle direction:** B/C/D share the complete approved customer business capability set. Evaluate Device/Care, Diagnostic/Safety, Recommendation, Lifecycle and Commerce/Review worker responsibilities, using the smallest structure supported by pilot evidence. Workers remain read-only; primary agents propose and resume each distinct customer-approved action. The Device/Diagnostic/Recommendation rows below document the first intake slice, not a cap on lifecycle responsibilities.

**Proposed for owner approval.** One Pydantic AI runtime serves B, C and D in the existing architecture. The ratified constitution governs tool autonomy, credential verification and research write enablement. [Constitution](../../.specify/memory/constitution.md) · [System design](system-design.md).

## Responsibilities

| Agent | Context and output | Tools, stopping and safety |
| --- | --- | --- |
| B — Single Agent | Customer-visible history, verified selections and evidence. Produces the shared customer reply. Handles device records, triage and recommendation directly. | Selects any authorized shared read and can initiate a proposal at the primary boundary. Clarifies missing or ambiguous data, escalates danger, abstains on insufficient evidence and stops at a supported reply, approval wait or bounded error. |
| C/D — primary orchestrator | Same context and customer reply as B. Adds validated worker evidence when relevant. | Selects shared reads or delegates to the relevant worker. Owns clarification, final recommendation, proposal and deferred execution. Guards each step with shared policy. Stops on the same conditions as B. |
| C generalist / D Device on `device_context` | Owned device selection or query. Returns matching references, history and recorded warranty evidence, or unmet fields. | Device list/detail/history and warranty reads. On ambiguous matches return a selection need. On denied, missing or unavailable records return the corresponding state with no private detail. Stop when the requested evidence is available or the lookup cannot proceed. |
| C generalist / D Diagnostic on `symptom_triage` | Appliance context, reported symptoms and verified safe context. Returns urgency, evidence summary, uncertainty and unmet fields. | Uses supplied context without additional tool grants. Flags danger and stops routine intake. Requests relevant missing symptoms when safe. Abstains from definitive diagnosis or hazardous repair guidance. |
| C generalist / D Recommendation on `service_options` | Service need, verified service area and relevant constraints. Returns evidenced offering/provider references, gaps or no match. | Catalog and eligibility reads. Ask for location if coverage cannot be checked. Stop with eligible results, an empty result or unavailable evidence. Never infer prices, coverage or availability. |

Workers are read-only and do not delegate. The primary agent decides whether further information, direct reads or worker calls are useful. Worker errors become typed results, so the primary can retry within shared policy, clarify, abstain or offer Manual. Every authenticated read is constrained by verified owner and operation. Only Java can approve or commit a real action. [Typed contracts](agent-contracts.md).

```mermaid
flowchart LR
  A[Customer turn] --> P[Primary agent]
  P --> G[Deterministic policy]
  G --> R[Authorized shared reads]
  G -->|C and D only| W[Relevant read-only worker]
  W --> G
  R --> P
  G -->|validated proposal| J[Booking proposal and status]
  J -->|verified decision| D[Resume persisted tool by action ID]
  D --> J
```

Use native Pydantic AI agents, typed output validation and agent delegation through callable tools. Use deferred tools and persisted native history if S2 confirms restart semantics. A fixed pipeline would add calls for steps the customer does not need. A separate workflow engine adds another state boundary. The proposed single runtime uses existing checkpoint and polling boundaries. [Spike plan](../engineering/spike-plan.md).

## Conceptual trajectories

These are permitted examples, not fixed routes. C and D use the same delegation names, inputs, scoped tools and step rules in every row.

| Scenario | B direct path | C/D shared path | Customer outcome |
| --- | --- | --- | --- |
| J1 history | Select device detail/history reads. | Delegate `device_context` or read directly. | Recorded history, empty state or owned-device clarification. |
| J2 warranty | Select recorded warranty read. | Delegate `device_context` or read directly. | Recorded status. Claim assessment remains with Manual. |
| J3 unregistered | Triage from symptoms and optional appliance description. | Use `symptom_triage` when useful with no device ID. | Safe next step without registration. |
| J3 missing information | Ask a targeted Vietnamese question. | Worker returns missing fields and primary asks the question. | Persist and resume with the answer. |
| J3 unsafe symptoms | Escalate through the shared safety policy. | Escalate directly or on worker risk evidence. | Safety escalation without routine proposal or hazardous advice. |
| J4 no eligible provider | Read eligible offerings for verified area. | Use `service_options` or read directly. | Empty result and optional Manual or revised inputs. An upstream error gets a separate outcome. |
| J5 approved request | Select read/confirmation steps, then defer at the primary boundary. | Workers supply only needed evidence. Primary selects and defers the same action. | Android approves directly in Java. AI resumes by ID. Java returns actual request reference and status. |
| J6 rejected, expired or unknown | Primary renders recognized outcome. | Same primary policy. Workers are unnecessary. | Rejected/expired closes without execution. UNKNOWN retains the original reference for lookup. |

## Research controls and acceptance

Trusted server-side configuration assigns B/C/D and budget mode outside customer and model inputs. Alternative routing uses the same primary instructions in C/D, same labels, objectives, history projection, schemas, allowed reads, retries and stop rules. Only versioned worker role instruction text changes. Compare resolved manifests before use. Keep B comparable through the same validated tool set, model/settings, policies and customer response contract.

Track one task-level usage ledger across turns, orchestrator, workers and retries, including restart. Natural and Equal Budget follow the approved study design. Freeze numerical limits, model and provider after pilots. Budget exhaustion prevents new execution attempts and remains in study denominators. Permit status-only reconciliation for uncertain prior execution. Link trusted condition and run IDs to actual API and persisted evidence for mandatory Study A and Study B. [MVP studies](../product/mvp-scope.md) · [Evidence ownership](data-ownership.md).

**Acceptance.** Walk J1–J6 through all modes. Verify policy blocks invalid selections, cross-owner data, unsafe guidance and worker writes. Confirm optional delegation, identical C/D manifests outside role instructions, one shared usage ledger, and a Java-confirmed outcome before success. S1–S3 cover framework delegation, deferred serialization and usage assumptions. S4–S9 cover credentials, Java integration, recovery and environment readiness.
