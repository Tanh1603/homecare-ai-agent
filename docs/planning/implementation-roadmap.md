# Phase 07 implementation roadmap

**2026-12-05 lifecycle rebaseline:** F01 remains accepted. Execute F02's complete Manual paid-repair journey first, then F03 scoped identity, F04 lifecycle reads, F05 controlled orchestration, F06 domain-owned customer actions, F07 multi-stage recovery, F08 Android journey, F09 evidence and F10 runner/scorer in dependency order. Earlier intake-only exits and fixed research counts below are historical planning estimates. Use pilots to revise them before G3. Scope approval permits autonomous feature work; G1/G2 still gate research writes.

**Owner-approved roadmap.** Project preparation is closed. F01 has entered requirements review. The pilot and protocol freeze remain pending. [F01 specification](../../specs/001-python-service-foundation/spec.md) · [Feature catalog](feature-catalog.md) · [Dependency map](dependency-map.md) · [Traceability matrix](traceability-matrix.md).

## Delivery and gates

| Stage | Proposed leads and parallel work | Exit evidence |
| --- | --- | --- |
| Foundation and early validation | AI takes F01 through feature approval, then S1–S3 as separately authorized. Platform/Android start F02 and S9 preparation. Platform and Booking prepare S4–S7 in isolated engineering targets. Product/domain begin D-10 reconciliation. Research prepares R01, recruitment/ethics, rubric and fixture inventory. | Locked toolchain, evidence from approved spikes, isolated reset plan, named owner for each cross-repo contract. |
| Real reads and write boundary | AI develops F04/F05. Platform delivers F03. Booking/Provider develop F06 under controlled engineering conditions and settle freshness. Android can validate chat/selection UI with development fixtures. Research/AI prepare evidence schema and scorer cases. | Scoped actual reads, B/C/D parity evidence, durable Booking checks, independent Manual and reproducible resets via F02/S9. |
| End-to-end research integration | AI/Android deliver F07/F08. F09 joins authoritative evidence. F10 runs a small engineering acceptance fixture on actual isolated services. Complete G1/G2 before research write enablement. | Signed readiness record and integrated J1–J6 evidence for the actual HomeCare target, including one result across commit timeout, expiry replay and restart. |
| Pilot, freeze, execution | Research leads R02 then R03 with reviewer, participant and engineering support. | Both pilots accepted, protocol/manifests frozen, 720–1,080 Study A runs scheduled, Study B counterbalanced, independent audit and reproducible analysis. |

- **G1 — D-10 reconciliation.** Product and Booking/domain decision owners record formal scope and release of research writes. Architecture approval is design evidence. Prepare this decision in parallel.
- **G2 — Runtime sign-off.** API, Platform, Android and Research owners attest scoped issuance and grants, authoritative Provider freshness, Booking atomicity/idempotency/recovery, Android direct approval, Manual independence, isolated reset and traceability. Preflight writes require existing engineering-test authorization and a separately isolated target. If that authority is absent, obtain the applicable domain or D-10 authorization before write-path preflight. Read-only and fixture validation can proceed independently. Study write enablement requires G1 and G2.
- **G3 — Protocol freeze.** Research owner accepts evidence joins, C/D controls, scoring, staffing, ethical clearance, recruitment feasibility and pilot cost. Keep both studies mandatory. Sandbox results support development. Production is deferred.

## First feature and workflow

**F01 is the first feature.** It has no dependency on D-10, identity delegation, a Java mutation or a live provider. Its acceptance gate is a clean checkout synced from the lockfile, a documented runnable FastAPI health path, a failing then passing test, and passing lint, format check, type check and unit tests locally and in CI. Keep package boundaries minimal. Requirements and design approval precedes planning.

### Clarifications for later feature specifications

- F02 provisions the environment and seed first. S9 validates the provisioned target and supplies F02 acceptance evidence.
- F04 remains one feature. Its tasks should cover persisted conversation and incrementally verified read-tool slices.
- F08 integrated acceptance for Study B exercises both B and D through Android and requires F05 evidence. Early Android work may use development fixtures.
- Each owning feature adds its instrumentation with the behavior it measures. F09 joins, validates and exports that evidence.
- The dependency sequence is provisional. A duration-based critical path awaits actual effort data and owner availability.

The checked-in Spec Kit installation exposes these skill names. Use one canonical `spec.md`, `plan.md` and `tasks.md` per approved feature, held in the AI planning repository for cross-repo slices. Link owning-repo changes and evidence back to those artifacts.

1. Select the next unblocked feature. Run `speckit-specify` and use `speckit-clarify` for unresolved requirements. Obtain requirements/design approval.
2. Run `speckit-plan`, `speckit-checklist`, `speckit-tasks` and `speckit-analyze`. Cite applicable constitution gates and resolve material findings.
3. Obtain implementation approval. Run one implementation workflow using `speckit-implement` and applicable Superpowers TDD, debugging, review and verification practices. Apply Ponytail full without weakening required outcomes. Attach test evidence before advancing.

## Capacity and decision points

Track unresolved Python 3.12 availability, isolated platform access, scoped identity, D-10 and eligibility freshness by role. Measure effort in the first slice and spike/pilot results before committing dates. Shared domain and platform contributors can move the critical path. Protect recruitment and ethics lead time, domain ground-truth validation, review and compute budget from being pushed to the final stage.

The audit reserves approximately 16 reviewer-hours for 72 transcripts across two reviewers. Ground-truth validation for 40–60 cases and anomaly review are additional. Study B's proposed 18 completers imply 108 task sessions and 54 questionnaires at two tasks per condition. Confirm capacity and attrition after pilot. Use pilot tokens, dated rates, retries and reset throughput to estimate cost and duration. [Pilot and workload](../research/experiment-design.md) · [Research readiness](core-readiness.md).
