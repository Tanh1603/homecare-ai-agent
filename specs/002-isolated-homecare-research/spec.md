# Feature Specification: Isolated HomeCare Research Environment

**Roadmap ID** — F02

**Status** — Requirements defined. Actual HomeCare acceptance requires the designated isolated target and test identities.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Reproducible and isolated research data (Priority: P1)

As an engineering or research operator, I can provision and restore a versioned synthetic baseline in the actual HomeCare stack and export authorized evidence before resetting.

1. Given an authorized research target, when the operator provisions it, then database, cache, queues, outbox and external effects are isolated from other HomeCare environments.
2. Given a versioned seed, when S9 performs two clean restores, then authorized API evidence establishes equal fixture state and no cross-run queued effects.
3. Given a request against an unapproved destination or missing isolation configuration, the operation fails before writes.

### User Story 2 - Manual baseline with AI offline (Priority: P1)

As a customer with a synthetic test account, I can complete a directed paid-repair, quote-required service journey in Android while AI is offline.

1. Given an owned saved address and an eligible offering, when the customer submits through the existing Manual flow, then Gateway and Booking persist one request and Android shows the result.
2. Repeat with an unregistered appliance. A foreign or invalid address produces the approved denial without a persisted request.
3. Independent Organization and Technician test actors perform the supported acceptance, diagnosis/survey, quotation, assignment, work and completion transitions under their own authenticated identities. The customer reviews and decides on the quotation, applicable extra cost and completion through Manual Android; no actor is impersonated.
4. The customer sees authoritative booking and payment status, uses only a supported isolated payment mechanism, submits a service review and sees the resulting care history when the domain actually records it. A local Booking payment ledger entry alone is not proof of bank settlement.
5. Cancellation, expiry, provider rejection and lost-response branches are verified at their supported state boundaries without duplicate writes or fabricated success.

### Edge Cases

A reset must stop or isolate eligible background work. Pending actions, delayed outbox messages and test identities must not leak between runs. A matching API result alone cannot prove the reset when old state could satisfy the same query.

## Requirements *(mandatory)*

- **FR-001** — Reuse actual Gateway, Java services and schema with isolated network, persistent stores and side-effect destinations. Record target identity and revisions.
- **FR-002** — Version synthetic fixtures, verify their initial predicates, preserve prior evidence outside the reset boundary and prove repeatable restoration in S9.
- **FR-003** — Verify the complete existing Android Manual paid-repair lifecycle with AI offline, including independent Organization and Technician transitions, customer quotation/completion decisions, supported payment status, review and care readback. Do not add AI write routes to satisfy F02.
- **FR-004** — Use research-only test identities. Keep credentials out of version control and prohibit public/shared production destinations. Study execution and AI-originated research writes stay gated.

## Success Criteria *(mandatory)*

- **SC-001** — Two resets yield matching fixture predicates without cross-run effects.
- **SC-002** — A real Manual Android journey reaches review after completed service, with authorized persisted readback at request, quotation, booking, payment, completion, review and care milestones. Record unsupported or blocked branches explicitly. Foreign address denial has zero request side effect.
- **SC-003** — The evidence bundle links target, runtime refs, seed and reset IDs to gateway and persisted results.

## Assumptions

Existing fixed-name development Compose is source evidence, not the authorized research target. Target, test-account provisioning and approved no-effect external-service configuration must be confirmed before end-to-end execution. [Roadmap](../../docs/planning/feature-catalog.md) · [Readiness](../../docs/planning/core-readiness.md).

