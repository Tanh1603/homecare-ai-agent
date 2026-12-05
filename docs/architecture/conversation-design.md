# Phase 04 conversation design

**2026-12-05 lifecycle direction:** One conversation can span multiple independently approved customer decisions and externally driven state changes. Persist action references and authoritative refresh results per step. A prior successful action cannot authorize a later quotation, cost, completion or review decision. Preserve UNKNOWN until owning Java reconciliation and use existing notifications/refresh without a new autonomous event system.

**Proposed.** A conversation is an authenticated, versioned thread. A turn records one accepted customer message or selection and its reply. A run executes agent work for that turn and may wait for a Java decision. The same task budget survives clarification turns and resumed runs. AI owns conversation state. Booking owns recorded action and domain outcomes. [Data ownership](data-ownership.md).

```mermaid
stateDiagram-v2
  [*] --> Open
  Open --> Running: accept turn
  Running --> Open: answer or terminal reply
  Running --> AwaitingInput: ask or offer choices
  AwaitingInput --> Running: accept matching input
  Running --> Registering: checkpoint before registration
  Registering --> Registering: recover by stable key
  Registering --> AwaitingApproval: persist Java action reference
  Registering --> Open: definitive registration failure
  AwaitingApproval --> Resuming: Java confirms approval
  AwaitingApproval --> Open: Java closes action
  Resuming --> Open: Java outcome confirmed
  Resuming --> Reconciling: execution response uncertain
  Resuming --> Open: Java confirms expiry or failure
  Reconciling --> Open: Java outcome confirmed
  Open --> Closed: end conversation
```

## Turn and context rules

The trusted research runner binds usage to its assigned case or participant task. Customer chat starts a new task ledger only after the service validates a distinct task transition from a terminal task. Clarification, replay, reconnect, expiry or resumption for the same task never resets its ledger.

1. Authenticate the actor. Accept an owned conversation and expected version. Store a unique client message ID and content fingerprint with the turn. Replay the prior acknowledgement or result for identical retries, even after the conversation version advances. Conflicting content for the same ID or a stale new turn returns conflict and a refresh path.
2. Allow one active agent turn per conversation. A pending approval releases the worker. Permit status refresh or a typed cancellation/edit intent during approval. Resolve the original action through Java before issuing a replacement. A transport timeout leaves the existing run visible on reopen.
3. Project only relevant visible history, verified selections, current evidence and unresolved fields into the model. Persist original typed messages plus native invocation history needed for checkpointing. A new symptom or selection can invalidate dependent recommendations. Recheck staleness and ownership at the tool boundary. Reopening a thread restores pending fields and choice references where still valid.
4. The primary selects reads and relevant delegates. Severe risk takes precedence over routine clarification and proposal. For safe uncertainty, ask only for fields needed to advance and retain their answer through the next turn. Render choices from owned devices, eligible offerings and saved addresses. Provide the Manual route when evidence remains insufficient or the service fails.

## Approval, cancellation and recovery

Persist the deferred invocation and stable proposal key before registration. Associate the returned Java ID and version with the run before showing approval. On registration response loss, recover the same ID by the approved stable-key contract. Android renders canonical details from Java and submits the customer's decision directly. Reconnect reads the persisted run and current action state. A bounded background poller with an expiring lease observes Java decisions, then resumes the exact approved call by ID without an extra customer message. Block new execution after expiry, rejection, verified supersession or budget exhaustion.

Cancellation closes local work and stops new attempts. The authenticated customer closes a registered action directly in Java through POST `/research-actions/{id}/close`. AI observes CANCELLED or SUPERSEDED after Java serializes closure against decision and execution. If cancellation races with execution, report the committed outcome when known or reconcile the existing reference when uncertain. Fresh Manual tasks remain independent. A replacement requires the latest action's confirmed SUPERSEDED state and no committed success in the chain. [Action contract](action-execution.md).

On ambiguous execution, persist UNKNOWN as an observation, preserve the action reference and reconcile by status. Display UNKNOWN even if an ordinary read returns APPROVED. Reopen and restart recover leased work without creating another request. Show a confirmed request ID and state only after Java confirms the outcome. Render pending, rejected, cancelled, superseded, expired and failed distinctly. Record correlation across agent run, deferred call, Java action and domain result. Keep credentials and unnecessary personal data out of checkpoints and traces.

**Acceptance.** Simulate reconnect during clarification and approval, identical replay and conflicting concurrent turns, rejection/expiry, cancellation racing execution and loss after commit. Recovered runs show the original Java outcome at most once as a customer result. Design assumptions on native history/deferred serialization and restart recovery remain S2/S6/S8 dependencies. Formal D-10 reconciliation and research readiness still gate real writes. [Spike plan](../engineering/spike-plan.md).
