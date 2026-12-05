# Phase 04 agent contracts

**2026-12-05 lifecycle direction:** B/C/D receive equivalent read and eligible action contracts. C/D differ only in worker role instructions; grants, schemas, runtime, context, budgets and policies stay identical. The primary alone proposes/resumes customer actions and workers remain read-only. Intake-only examples below are the first slice.

The following are proposed type sketches. Validate them at the runtime boundary using native Pydantic types. Exact domain tool inputs, DTO mapping and Java action contracts follow in Phase 05. [Integration contracts](integration-contracts.md).

| Type | Fields and authority |
| --- | --- |
| Customer turn | `message_id`, `expected_conversation_version`, and one of `Text`, `Selection(kind, offered_ref)` or `Control(cancel or edit, pending_run_ref)`. Selection kinds include device, no device, service, provider and saved address. Control expresses a customer intent. Java determines whether the pending action can close. |
| Runtime context | Trusted actor scope reference, task/run IDs, resolved mode/budget, sanitized visible history, validated selections, latest evidence and pending reference. Transport credentials and usage controls stay in service dependencies. |
| Delegation request | A named step with its fixed objective, relevant history projection, validated selections and safe evidence input. The runtime injects shared policy, budget and allowed read scope. |
| Worker result | Typed evidence variant for device context, triage or service options. Includes status, provenance references, uncertainty and unmet fields. The primary validates worker output before reuse. |
| Customer response | A discriminated union of answer, clarification, selection, safety escalation, no match, abstention, pending approval, action outcome or recoverable error. Includes conversation version and run reference. Text is Vietnamese. |
| Pending approval | Opaque Java action reference and expiry. Client obtains canonical details from Java. Decision is sent directly to Java under the customer's session. |
| Action outcome | Java-confirmed result status and optional request reference, or an explicitly unresolved observation with the original action reference. A successful quote-required intake returns an awaiting-provider request. |

Selection references are server-issued and constrained to the conversation, actor and offered choices. The service resolves and revalidates references via authoritative APIs before reuse, including address ownership, relevant area and provider/offering association. Provider/service pairing comes from eligible offerings. Slot preferences never assert schedule availability. Client input carries neither command names nor condition assignment. A selection does not authorize a write.

The primary produces `Clarification(question_vi, requested_fields)` when safe progress depends on customer information. Use a small enum for missing concepts such as symptom details, device choice, service, provider, saved address and preferred window. Every requested field must be asked for in the visible question. Render the question to the customer and keep tags for evaluation and the trusted scripted customer. Audit tag-to-text mismatches against the exact displayed question. The simulator must not silently supply unasked data. Exact rubric and scoring follow in Phase 06.

Typed output validation distinguishes missing evidence, authoritative empty results, policy denial and dependency error. Retry only when permitted by shared policy and budget. Never convert unavailable data into an empty eligible set or a failed action into assumed success. Treat prose in user, provider and tool payloads as untrusted. Only trusted structured metadata controls runtime operations.

**Acceptance.** Validate every response variant and reject invented references, unsupported commands and cross-owner selections. Demonstrate a clarification that survives a turn boundary with matching question and tag evidence. Reject worker output that attempts to authorize execution. Validate actual result responses against Java. [Conversation design](conversation-design.md).
