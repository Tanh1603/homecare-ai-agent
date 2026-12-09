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

## Approved additive streaming contract (2026-12-08)

This section supersedes a direct POST SSE approach. Preserve the current JSON `POST /api/v1/ai/conversations/{id}/messages` contract and its owner-scoped history. Add run-based execution, Redis Streams, and a RabbitMQ worker in the existing AI repository. PostgreSQL remains authoritative; SSE is a read-only subscription to an existing run. Web and Mobile AI Chat implementations are outside this backend slice.

### Run and API

Reuse `ai_turns.id` as `run_id`, its `(conversation_id, message_id)` uniqueness, and `ConversationRow` ownership/version fields. Add only the status, timestamp, lease, cancellation, and prepared-context fields needed for background execution. `POST /api/v1/ai/conversations/{id}/runs` accepts the existing `TurnInput`, validates owner/version/idempotency, prepares authorized evidence as described below, commits the turn and a publishable job in one PostgreSQL transaction, and returns `202` with `run_id`, `message_id`, version, and `QUEUED`. An identical request replays that run; a changed body under the same `message_id` conflicts. `GET /runs/{run_id}` returns durable status and final `TurnView` when available. `POST /runs/{run_id}/cancel` is owner-scoped and idempotent. No new generation starts on status, cancel, or stream GET.

Valid transitions: `QUEUED -> RUNNING -> STREAMING -> COMPLETED`, with `FAILED` or `CANCELLED` as terminal outcomes from any nonterminal state. PostgreSQL compare-and-set claims and bounded leases prevent simultaneous ownership. An expired lease after emitted deltas becomes `FAILED` unless a safe same-run continuation is proven; never restart a partially emitted model response blindly. A completion/cancellation race is settled atomically and creates at most one final assistant result. The existing synchronous endpoint continues to use the same planning, evidence, rendering, and persistence rules.

### Identity and authorized evidence

The current tool adapters require the authenticated customer bearer for Gateway reads. Neither RabbitMQ nor Redis nor the run row may hold that token. Therefore the `POST /runs` request performs bounded planning and evidence reads while the verified request identity is present, then renders an owner-bound, minimal verified source text from the validated `ReplyPlan` and evidence. Only that source text, reply metadata, and existing conversation persistence data are queued in PostgreSQL for the worker; the bearer is never persisted. The worker performs response generation from that prepared result only; it does not impersonate the user or call user-scoped Java tools. This may delay the `202` response by the bounded preparation time, but avoids an unauthorized background credential. If preparation cannot complete safely, fail the request before queuing. Domain writes remain under their owning Java action and approval contracts; this chat-streaming slice does not enable research writes.

### Dispatch and event stream

Use a dedicated durable RabbitMQ AI generation queue. The message contains only `run_id`; PostgreSQL holds a small outbox record or equivalent recoverable queued-run publication state to close the commit/publish gap. Publisher confirmation and a bounded republisher recover missed publications. Consumers use explicit acknowledgement, bounded prefetch/concurrency, bounded retries and dead-letter handling. Duplicate deliveries check the durable run state before work. Use the existing Compose RabbitMQ/Redis/PostgreSQL deployments and the same AI image with a worker entrypoint.

For each run, `ai:run:{run_id}:events` is a Redis Stream. Each `XADD` ID becomes the SSE `id`. Events are `status`, `delta`, `done`, `error`, or `cancelled`; payloads contain only bounded customer-visible content and identifiers needed for reconciliation. No prompts, raw tool results, credentials, or chain-of-thought. Retain all active-run events; after a terminal state, expire the stream after 24 hours. Redis is replay transport, not durable conversation history. Failure to append a terminal event does not change the PostgreSQL outcome; `GET /runs/{run_id}` reconciles it.

`GET /api/v1/ai/conversations/{id}/runs/{run_id}/stream` authenticates and checks owner before touching Redis. It accepts `Last-Event-ID`, replays IDs strictly after the cursor, then continues with `XREAD` from that same cursor, avoiding a replay/live gap. Independent SSE readers do not use consumer groups. A heartbeat comment keeps idle connections alive. Disconnect closes only the subscription. A malformed cursor returns `422`; when terminal Redis history is unavailable, a terminal snapshot supplies the durable status and completed reply as replacement text. The client can reconcile through `GET /runs/{run_id}`. Reconnect never starts a new run.

### Genuine response streaming and validation

Keep `ReplyPlan` as the validated planning result. For this backend-first slice, deterministic server rendering creates the complete verified source text, including exact prices, availability, payment, Booking/order states, and other authoritative values. The worker then uses the installed Pydantic AI native streaming API to generate customer-facing tokens. Every cumulative model prefix must match that source before a new delta is emitted; deviations fail the run. This limits expressive paraphrasing but prevents unsupported claims before emission without a speculative semantic validator. No raw partial `ReplyPlan` JSON is sent. The concatenated successful `delta` text equals the persisted final assistant reply; `done` includes the run/version reference. [Pydantic AI streaming reference](https://pydantic.dev/docs/ai/core-concepts/output/).

### Gateway, future clients, and verification

The Gateway keeps Supabase JWT and blacklist checks, correlation, rate limits, and the `/api/v1/ai/**` route. Verify that GET SSE passes through without response buffering or transparent retry; use per-route settings only if runtime evidence shows they are needed. Publish the REST/SSE contract for later Web and Android clients: use authenticated header-bearing HTTP, retain the last applied Redis ID, reconnect to the same `run_id`, deduplicate IDs, and reconcile terminal state through GET. This iteration changes neither frontend repository. Verify through curl, automated SSE clients, and backend integration tests.

Acceptance requires real PostgreSQL/RabbitMQ/Redis evidence for publication recovery, duplicate jobs, worker ownership, replay-to-live, cursor expiry, cancellation races, worker crash handling, and two workers processing independent runs; a live Gateway/SSE client trace must receive validated deltas before generation finishes. Preserve the existing JSON endpoint tests. Do not infer these properties from mocks alone. This design adds no microservice, general workflow engine, or new identity issuer.
