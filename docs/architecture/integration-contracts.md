# Application and domain contracts

**2026-12-05 lifecycle delta:** Keep the Gateway and Java domain boundary. The Booking request action is the first implementation; subsequent customer mutations use the same typed proposal/decision/result contract in their owning Java service, each with operation-specific scope, resource/version and replay retention. Household, Booking, Review and applicable payment-status reads require verified customer scope. Organization and Technician commands remain under their own identities. The older request-specific matrices below are first-slice contracts.

**Status.** Paths in the next table are PROPOSED, Gateway-relative under `/api/v1`. Reuse the existing API envelope and correlation conventions. The [verified capability matrix](../discovery/api-capability-matrix.md) identifies the existing domain routes and their limitations.

| Caller → authority | Proposed operation | Contract |
| --- | --- | --- |
| Android or Study A runner → AI | POST /ai/conversations, GET /ai/conversations/{id} | Start or reopen an owner-scoped conversation. Return version, messages and current action reference. |
| Same → AI | POST /ai/conversations/{id}/messages | Client message ID, expected conversation version, Vietnamese text or an owned selection reference. Return a bounded result or run reference, version and typed reply: answer, clarification, escalation, proposal, pending or outcome. Identical retries replay the prior result. Reuse of a client message ID with different content returns conflict. Stale concurrent turns receive conflict and refresh. |
| Same → AI | GET /ai/conversations/{id}/runs/{runId} | Poll for current run/turn and actual outcome after reconnect. Polling is a convenience. Server-side recovery also resumes pending calls. |
| AI → Booking | POST /research-actions | Register a quote-required proposal with scoped workload authority, verified customer context and stable proposal key. Java validates and freezes canonical payload, digest, actor and expiry. Identical registration replays its ID. A change under the same key conflicts. A replacement uses the latest superseded action as its predecessor, with one successor per predecessor and no further replacements after success in the chain. |
| Android or separate scripted customer → Booking | GET /research-actions/{id}, POST /research-actions/{id}/decision | Retrieve Java's canonical display payload and expiry. Personal customer JWT authorizes approve/reject for exactly that ID and digest. Java verifies owner, state and expiry. Repeated identical decision is safe; conflicting/stale decisions fail. |
| Android or separate scripted customer → Booking | POST /research-actions/{id}/close | Personal customer JWT for the exact action ID and digest. Cancel or supersede a pending or approved action before claim. Return CANCELLED or SUPERSEDED on closure, or the committed outcome if execution won. |
| AI → Booking | POST /research-actions/{id}/execute, GET /research-actions/{id} | The bound workload supplies only the ID. New execution requires execute permission and current approval. An authorized lookup or committed-success replay returns the recorded result after approval expiry. Lookup returns authoritative state, failure code or request reference. |

Use bounded HTTP requests with an overall run deadline, per-hop timeouts and limited backoff inside the shared budget. Reads may retry transient failures. After ambiguous writes, reconcile by stable registration key or action ID before any replay. Return machine-readable validation, authentication, forbidden, absent, conflict/expired and unavailable errors with correlation ID. Model-facing errors exclude secrets, raw upstream bodies and private record details.

## Typed tools and saved addresses

Use one typed adapter per business operation inside one service. Approved inputs and outputs cross the model boundary as validated minimum-data views. Reuse Java DTO semantics for identifiers, paging, enum values and time windows. Preserve missing data, empty results and upstream errors as distinct outcomes.

| Contract | Java evidence / output |
| --- | --- |
| get_my_devices, get_device_details, get_care_history | Household GET /devices, /devices/{id}, /devices/{id}/care-history under /api/v1. Owner-scoped device pages, detail or history items. |
| check_warranty | Household GET /devices/{id}/warranties. Return recorded status and dates with uncertainty for missing data. Claim eligibility remains a Manual question. |
| search_services, find_eligible_providers | Provider GET /services and /services/eligible. Require confirmed location for coverage. Return evidenced offering/provider pairs, fee terms and qualification/coverage evidence as available. Empty eligible set stops proposal. Availability stays unknown. |
| create_service_request | Deferred typed action identifying one quote-required offering/provider, issue, selected saved address, requested future window and optional owned device. Return Java action reference, followed by actual request ID/status or explicit failure/unknown. |

Android reuses personal saved-address selection. The scripted customer supplies an equivalent selected reference. Resolve address ID under the owner and use its authoritative area for eligibility. Missing address goes to Manual address management. Re-resolve before commit. If the address, offering, fee terms or other displayed material changes, require a fresh proposal. Show canonical address and terms in the approval card through Java. Keep precise address/contact details out of model prompts.

## Trust and identity

Gateway and receiving services must verify a trusted JWT signature via configured JWKS, expected issuer/audience and validity interval. Derive the personal actor from verified subject. Reject organization context on personal journeys. **PROPOSED** verify constrained delegation for allowed personal reads and proposal registration, with workload identity plus short-lived actor scope. Validate audience and allowed operation per hop. A user ID header or request body is insufficient. Keep customer decision credentials exclusively on the customer path. AI receives only credentials constrained to allowed reads, registration, status and approved-ID execution. It cannot use a customer token capable of calling Manual creation or approval. Exact token issuance/exchange is a platform dependency. Existing internal gRPC workload credentials do not confer this authority. No general write credential or domain database access for AI.

## Interaction sequences

For edits, Java serializes supersession against decision and execution on the original action and checks the full replacement chain at registration. Make the latest unexecuted original durably ineligible before exposing its replacement. An old approval or delayed execute call then observes SUPERSEDED. A success anywhere in the chain ends replacement intake. When outcome remains unresolved, render UNKNOWN ahead of any stale APPROVED read. [Action contract](action-execution.md).

At chat ingress, Gateway authenticates the Android session and forwards a signed, audience-restricted identity for AI. Keep the original broad customer bearer token out of the AI service. Bind every conversation, run and selected resource to that verified subject. For registration, Gateway/Java verifies both the calling workload and the delegated subject. For decision, route the customer's own authenticated call directly to Booking without passing through the AI process. For background execution, Java derives the actor and payload from the registered action and checks the authorized workload again. Reject unsigned actor headers and customer-decision calls made with AI workload credentials.

```mermaid
sequenceDiagram
 participant U as Android / runner
 participant G as Gateway
 participant A as AI
 participant H as Household or Provider
 U->>G: Owner turn
 G->>A: Authenticated conversation
 A->>G: Selected scoped read
 G->>H: Validate scope and read
 H-->>A: Domain result via Gateway
 alt More information needed
 A-->>U: Clarify in Vietnamese via Gateway
 U->>G: Next turn with selection
 else Evidence sufficient
 A-->>U: Answer or eligible offerings via Gateway
 end
```

```mermaid
sequenceDiagram
 participant U as Customer via Gateway
 participant A as AI via Gateway
 participant J as Booking
 participant DB as Booking database
 A->>J: Register with stable key and verified actor
 J-->>A: Immutable action ID and expiry
 A-->>U: Proposal reference
 U->>J: Fetch canonical display then approve or reject
 A->>J: Check status on resume
 alt Approved and valid
 A->>J: Execute approved ID
 J->>DB: Claim, revalidate, create request, store result in transaction
 DB-->>J: Commit request and outcome
 else Rejected or expired
 J-->>A: Closed without creation
 end
 opt Timeout or restart
 A->>J: Reconcile original ID
 J-->>A: Stored outcome or still pending
 end
 A-->>U: Verified outcome or unresolved status
```

## Minimum Java changes and prerequisites

### Phase 05 authorization matrix

| Operation | Customer app / same-subject study client | AI runtime | Java authority |
| --- | --- | --- | --- |
| Personal reads and saved address selection | Personal JWT for owned records | Allowlisted scoped reads only, including trusted resolution of selected references | Gateway verifies ingress. Household enforces personal scope and ownership. |
| Catalog and eligible offerings | Public active reads | Same approved adapter, confirmed location for eligibility | Provider owns filtering and evidence. |
| Register / resume / lookup | May look up own action | Register with scoped workload plus delegated actor. Execute and lookup only within registered workload/action binding. | Booking validates actor, kind, canonical terms, authorization and state. |
| Approve, reject, cancel or supersede | Personal JWT and exact action/digest via Gateway directly to Java | Denied | Booking verifies owner and serializes decision/close against execution. |
| Manual domain creation | Existing Manual customer permission | Denied | Existing Booking command and rules. |

**Minimum integration delta.** Gateway/identity must constrain routes, issue verifiable actor/workload delegation and demonstrate that Manual writes and customer decisions cannot be reached using AI credentials. Household reuses owned address list/detail and verification. Extend only if the existing read cannot validate the selected active address under the approved delegated identity. Provider reuses eligible-offering rules and must expose an authoritative point check if existing calls cannot meet the agreed freshness policy. Booking owns the proposed durable ledger and calls its existing command. Android reuses saved-address selection, reads canonical display, submits decisions/close and recovers status independently of AI. A scripted customer in Study A uses the same customer authority. No model credentials or generic command selector are exposed to the client. [Read contracts](tool-contracts.md) · [Action transitions and races](action-execution.md).

1. Gateway/platform owners add restricted AI and Booking action routes and enforce operation-specific actor/workload credentials. Verify both positive and negative token cases, including wrong owner and workload-only approval.
2. Booking adds one durable action record for registration, decision, lookup and execution. Enforce unique registration keys per actor/workload/operation, payload binding and single consumption. Lock or conditionally update the approved record, enforce TTL and invoke the existing directed create command. Persist request, action/result association and existing transactional event together. Roll back the claim on transaction failure. Persist definitive rejection/failure only when no domain commit occurred.
3. Reuse Household owner/address/device verification and Provider offering checks. Close the audited create-time coverage gap through an authoritative location-and-offering check, reusing Provider eligibility logic. Recheck active offering/provider association, qualification, fee terms, window validity and existing domain rules at registration and inside the Booking command at execution. Remote reads do not create a distributed lock. Domain owners must confirm the freshness policy for concurrent eligibility changes.
4. Verify same action under concurrent claims, expiry, edit, cross-owner access, changed eligibility, restart and response loss after commit. Recovery returns the original request ID. With unresolved status, keep polling within limits or show pending and resume later. A fresh Manual task stays available; resubmitting the same task waits for proof the earlier action closed without creation.

**BLOCKED for research writes.** Require formal D-10 reconciliation, a verified scoped identity path, all Java checks above and independent Android Manual E2E. The direction approved in Phase 01 authorizes architecture planning only. [Readiness gate](../planning/core-readiness.md).
