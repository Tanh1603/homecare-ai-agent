<!--
Sync Impact Report
Version change: 1.0.0 draft → 1.0.0 ratified (first adoption)
Principles: II clarifies autonomous selection and resumption; III specifies JWT verification
Sections added: Research and Integration Constraints, Development Workflow
Sections removed: none
Follow-up: none for ratification. Research write gates remain in force.
-->
# HomeCare AI Constitution

## Core Principles

### I. Java Domain Ownership

Java MUST own domain authorization, eligibility, rules and transactions. AI MUST access domain
data through approved APIs. Each change MUST identify the Java authority for affected operations.

### II. Customer-Authorized Execution

Android MUST submit the customer's decision directly to Java for the exact action and payload.
The agent MUST autonomously select tools and resume execution after approval by action ID.
The client MUST leave domain command selection to the agent. Booking MUST revalidate and atomically record
the request and outcome. Verify that edits require fresh approval and replays recover one outcome.

### III. Scoped Deterministic Authorization

The receiving authority MUST verify JWT signature, trusted issuer, audience and expiry, and enforce
operation scope and actor binding.
Tests MUST demonstrate that AI credentials cannot approve a proposal or submit a Manual write.

### IV. Service-First and Independent Manual Operation

A customer MUST be able to request service without registering a device. Verify that fresh
Manual intake works with AI offline and that an unresolved action is reconciled before resubmission.

### V. Shared B/C/D Contracts

B, C and D MUST share business tools, typed contracts, deterministic policies and budget accounting.
Reviewers MUST compare the runtime or study manifests to verify parity.

### VI. Controlled C/D Delta

Trusted configuration MUST assign study conditions. The C/D manifests MUST differ only in worker
role instructions. Verify this with an explicit comparison before the study freeze.

### VII. Actual HomeCare Outcomes

Studies A and B MUST use actual HomeCare integration. Primary domain results MUST link to Java
API responses and authorized persisted-state evidence. Sandbox evidence supports development.

### VIII. Reproducible Research

Record fixture and version hashes, initial state, conditions, resets and evidence exports for study
runs. Isolate research data, caches, queues, outbox work and external side effects.

### IX. Test-Driven Verification

Runtime changes MUST begin with a failing behavior check and end with passing affected checks.
Readiness claims MUST cite actual results at the affected boundary.

### X. Minimal Vertical Slices

Each slice MUST deliver a customer or evidence outcome. Review each new dependency and abstraction
against native or existing facilities. Defer additions whose need the slice does not demonstrate.

### XI. Privacy and Safety

Keep credentials and unnecessary personal data out of model inputs, logs and exported traces.
Verify deterministic safety and redaction. Restrict access, identity linkage and retention.

### XII. D-10 and Readiness

Research write enablement MUST follow formal D-10 reconciliation and documented runtime acceptance.
Authorized engineering tests against disposable or isolated test targets MAY gather prerequisite
evidence while study write routes remain disabled.

## Research and Integration Constraints

Study A MUST compare B/C/D with D−C as its primary controlled contrast. Study B MUST compare
A/B/D in the existing Android application on equivalent tasks and initial state. Preserve the
approved study controls, separate evidence environments and defer production deployment.
[Product scope](../../docs/product/mvp-scope.md) · [System design](../../docs/architecture/system-design.md).

## Development Workflow

Use Spec Kit for the canonical feature specification, plan and tasks. Route engineering process
skills through AGENTS.md and verify each applicable principle in the plan and review evidence.
[AGENTS.md](../../AGENTS.md) · [Engineering conventions](../../docs/engineering/conventions.md).

## Governance

The owner MUST ratify this constitution before it governs feature work. Amendments require an
approved rationale, impact review and semantic version update. Use MAJOR for incompatible changes,
MINOR for added or expanded principles and PATCH for clarifications. Resolve conflicts with
approved HomeCare decisions through the relevant owners and record the resolution.
[Research readiness gate](../../docs/planning/core-readiness.md).

**Version**: 1.0.0 | **Ratified**: 2026-12-02 | **Last Amended**: 2026-12-02
