# Phase 05 approval and execution contract

> **Status: Superseded / Deferred (Historical).** Autonomous Java `ActionProposal` write execution is **not** implemented in V2. The active V2 architecture uses read-only tools plus native Android UI handoff (see [system-design.md](system-design.md) and [../api/run-streaming.md](../api/run-streaming.md)).

**Approved lifecycle contract, blocked for research writes.** `create_service_request` is the first model-selectable mutation in B/C/D. Later supported customer decisions receive separate immutable proposals, direct authenticated approval and owning-service durable execution; this Booking-specific protocol is the first concrete case. Registration prepares a proposal. After direct authenticated customer approval, the primary runtime autonomously resumes the same invocation by Java action ID. Workers stay read-only. The client supplies selections and customer decisions. Java owns the execution result. [Lifecycle audit](../discovery/lifecycle-scope-change-2026-12-05.md) · [Approved authority boundary](integration-contracts.md).

## Immutable proposal

`create_service_request(offering:Ref<Offering>, provider:Ref<Provider>, address:Ref<SavedAddress>, device?:Ref<Device>, issue:string, preferredStart:Instant, preferredEnd:Instant)`. References must match current customer selections. Require a quote-required active offering paired with the selected provider, an owned active saved address, optional owned device, bounded nonblank issue and future window with end after start. Resolve service category, survey requirement and fee terms from authoritative sources. Ignore no unknown parameters: reject them. No order, claim, deposit, price override or free-text address fallback.

Proposed Java `ActionProposal` contains action ID, action kind, actor binding, authorized workload, immutable normalized input, material display snapshot, payload digest, created/expiry instants and schema version. The canonical customer view shows one provider/offering, address snapshot, optional device label, issue, requested window with timezone, survey terms, fee amount/policy and applicable warnings, plus expiry. Clarify or stop if applicable fee terms cannot be established. Present the window as preferred and creation as intake. Java builds both the display and domain input from the same snapshot. Limit model view to safe references, terms and status.

1. Before POST registration, durably checkpoint the pending tool-call ID, actor/conversation/task binding, stable random registration key and exact normalized registration input. Java checks scoped workload plus verified personal delegation and all initial eligibility predicates. Enforce uniqueness on workload, actor, operation and key. Store a registration-input fingerprint separately from the approved material digest. A matching retry returns the original reference and current state, even after expiry. Changed input under that key conflicts. Serialize concurrent registrations.
2. Java computes a versioned SHA-256 digest over a canonical encoding of material fields, including IDs, normalized issue, address and fee snapshots, requested instants and optional-device presence. Specify stable field order, UTF-8, explicit nulls and UTC timestamp precision in shared test vectors. Bind decisions to action ID, owner, digest and Java expiry. Persist Java's returned ID and expiry in the AI checkpoint **before** exposing the approval card. After a lost response, replay the original registration key/input subject to valid delegation; if renewal is needed, wait for authentication. Never allocate a replacement key merely because the response was lost.
3. Android fetches the canonical view directly from Java. The Study A scripted customer uses an independent credential holder for the same seeded subject. Only that customer can decide. Agent tools, worker reports, chat text and client-side booleans confer no approval.

## State and serialization

On registration replay, authenticate and authorize first, then look up the scoped key and compare the original fingerprint before applying fresh eligibility checks. A previously registered action stays discoverable if the offering later changes. Validate current eligibility when creating a new action and again at execution. Retain the key/result or a non-reusable tombstone through the supported replay and recovery lifetime. Establish retention with the domain owner before enabling writes.

**Booking mapping.** For this slice use PAID_REPAIR with QUOTE_REQUIRED and the survey flow evidenced in `BookingModels.kt:233` and `BookingViewModel.kt:89–102`. Map the selected pair to serviceOfferingId/preferredProviderId, address to serviceAddressId, optional device to deviceId, issue to issueDescription, and requested instants to preferredStart/preferredEnd. Booking supplies validated serviceCategory and survey/fee terms. On success project only the durable request reference and domain status from ServiceRequestResponse. Persist any minimal result fields needed for consistent replay. The Android transport default for a missing fee cannot establish a published zero.

```mermaid
stateDiagram-v2
 [*] --> Pending: register
 Pending --> Approved: customer approves
 Pending --> Rejected: customer rejects
 Pending --> Cancelled: customer closes
 Approved --> Cancelled: customer closes before claim
 Pending --> Superseded: edit closes original
 Approved --> Superseded: edit closes original
 Pending --> Expired: deadline reached
 Approved --> Expired: deadline before claim
 Approved --> Executing: authorized ID only
 Executing --> Succeeded: commit with request
 Executing --> Failed: definitive no-create failure
```

Pending means pending approval. Executing is a claim inside the Booking transaction. A rollback discards that claim. A status read may still observe the prior committed state while execution holds the lock. UNKNOWN is an observer result for ambiguous delivery or commit, never permission to send a new request.

If execute delivery was ambiguous, an ordinary GET showing APPROVED cannot establish that the request is unsent. Keep the local UNKNOWN observation. Require a terminal Java result or a serialized check that fences any delayed execution before treating the task as definitively closed without a request. Test a delayed execute arriving after a status read and an in-flight claim invisible to an ordinary read. Only a fresh valid claim for the same ID may proceed after confirmed rollback, subject to remaining budget and deadline.

**Decision and close operations.** Proposed POST `/research-actions/{id}/decision` accepts approve or reject plus displayed digest. Proposed POST `/research-actions/{id}/close` accepts cancel or supersede plus digest under the personal customer principal. Use the same Java row lock/conditional version for decision, close, expiry and execute. Verify actor and digest on every transition. Same previously accepted decision retries return current state without reopening it. Conflicting decisions return conflict and the authorized current state. Reject is allowed only while pending. Cancel/supersede can close pending or approved actions. AI may request an edit in dialogue. Only Java-confirmed customer supersession permits replacement.

**Replacement chain.** Register a replacement with a fresh key and an immutable predecessor ID of the same actor/task chain. Booking serializes registration against the chain's current action and enforces at most one direct successor per predecessor for its lifetime. Only the latest action in SUPERSEDED may accept a new successor. An exact registration replay returns its original ID and never opens a new branch. An attempt to replace an older action conflicts. Once any action in the chain succeeds, the chain is closed to further replacements. For A → B → C with C succeeded, attempts from A, B or C return conflict with the existing outcome reference if the caller may view it. The replacement itself requires new customer approval.

| Competing operations | Deterministic outcome |
| --- | --- |
| Approve versus reject | First valid pending decision wins. Opposite decision conflicts. |
| Approve versus cancel/supersede | If closure wins first, later approval conflicts. If approval wins first, closure can still win before execution. Re-read Java state. |
| Expiry versus approve/execute | Inside the lock use Java server time. At or after expiry, an unclaimed pending/approved action expires. A valid claim obtained before expiry may commit after it. |
| Execute versus cancel/supersede | If closure gets the lock first, zero requests. If execution commits first, close returns the succeeded state/reference and blocks replacement. If execution rolls back, close rechecks the committed state. An ambiguous reply keeps the original reference pending reconciliation. |
| Concurrent executes, repeated poll or stale worker | Duplicate claimant waits or receives pending/busy and polls. A committed result returns the same request ID. A later claim must still satisfy all state, authorization, expiry and eligibility checks. |

## Atomic Java command and recovery

Call POST `/research-actions/{id}/execute` with the bound workload and action ID only. Authenticate and verify lookup authorization before returning a ledger result. Under the Booking lock, check for a committed success before checking approval expiry or fresh eligibility. A replay by the bound workload with current lookup authorization returns the original result even after approval expiry. GET also returns that result to authorized callers. Replay cannot claim the action again, invoke creation or emit another event. For a new execution require current execute authorization, binding, approval/digest and unexpired approval. Recheck active owned address, optional device, offering/provider association, coverage, qualification, current fee/display terms and requested window. Apply all existing Booking rules, including the own-organization restriction. A material change closes the old proposal for execution with a typed no-create outcome and requires fresh review. A changed eligibility predicate blocks creation. A dependency outage is retryable only after confirmed rollback, under the original action and remaining authorization/deadline. Provider freshness across services is still a domain decision. Fail closed until the accepted freshness rule can be verified.

Invoke the existing Booking domain command with Java-derived `CreateServiceRequestInput`. A unique durable relation binds each executed action to at most one request. Persist the Service Request, durable action success/result and existing transactional outbox event in the same commit. Recover prior success by ID before considering another execution. On definitive business failure, record a terminal failure only under serialization with confirmed absence of a committed request (or use a single transaction that commits the no-create outcome). If commit is ambiguous, query Java and reconcile before changing state. The existing optional process-local Manual idempotency cache cannot satisfy this guarantee. [Source transaction and replay evidence](../discovery/core-audit.md).

```mermaid
sequenceDiagram
 participant A as AI primary
 participant C as Customer
 participant J as Booking via Gateway
 A->>A: Persist invocation and registration key
 A->>J: Register immutable proposal
 J-->>A: ID and expiry
 A->>A: Persist ID before displaying card
 A-->>C: Approval reference
 C->>J: Fetch canonical view and decide
 A->>J: Bounded status poll
 alt approved, valid and budget available
 A->>J: Execute ID
 J->>J: Atomic claim, revalidate, domain commit and ledger
 else denied, expired or exhausted
 A->>A: Stop new execution
 end
 opt Lost result or worker restart
 A->>J: Read same action and request reference
 end
 J-->>C: Authoritative status via application
```

An expiring AI lease serializes resumption attempts; Booking protects the domain across workers and restarts. Fence stale lease holders at the checkpoint update. Check original task budget before new execution and retain all retries in usage. At exhaustion stop new proposals/executes, permit status-only reconciliation, and label any still-approved unexecuted action accurately until it closes/expires. Retry reads under bounded backoff/deadline, release lease between waits and reopen the same run later. Persist and render one outcome keyed by action ID/version. Do not allow an older poll response to overwrite a newer state.

**Rendering.** While execute remains ambiguous, the observation UNKNOWN takes precedence over an APPROVED response and renders “Chưa xác nhận được kết quả. Đang kiểm tra yêu cầu này.” Use “approved but unsent” only with no unresolved execution attempt. After Java reconciliation, map the authoritative outcome to Vietnamese. SUCCEEDED requires the recorded reference and shows “Đã gửi yêu cầu {requestRef}, đang chờ đơn vị dịch vụ phản hồi.” PENDING shows waiting. REJECTED, CANCELLED, SUPERSEDED and EXPIRED show distinct closure states. FAILED shows its safe reason. Offer reconciliation before linked Manual submission.

**Manual limit.** Android blocks same-task handoff submission until Java confirms closure without creation. Java enforces single consumption for the registered action across clients. An independently initiated Manual POST lacking that task/action identity cannot be globally deduplicated by this ledger. Preserve fresh Manual intake with AI offline. Verify both correlated handoff and independent Manual paths. Avoid inferring duplicate intent from address, device or time alone.
