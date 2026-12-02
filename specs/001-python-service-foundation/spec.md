# Feature Specification: Reproducible Python Service Foundation

**Feature Branch**: `main` (specification checkout)

**Roadmap ID**: F01

**Created**: 2026-12-02

**Status**: Requirements and design approved. Local implementation T001–T008 authorized on 2026-12-02. Exact-SHA CI acceptance pending.

**Input**: Establish a reproducible HomeCare AI service baseline with a local startup path, a process health endpoint and equivalent automated checks in development and CI.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Run from a clean checkout (Priority: P1)

A HomeCare contributor follows the README to reproduce the project environment and start the service on a local machine.

**Why this priority**: Contributors need a working baseline before adding feature behavior.

**Independent Test**: Start with a fresh checkout and the documented prerequisites. Synchronize the locked environment, start the service and send the documented health request.

**Acceptance Scenarios**:

1. **Given** a clean checkout and the pinned runtime and environment tool, **When** the contributor synchronizes dependencies using the README, **Then** setup succeeds without changing the committed lockfile.
2. **Given** the synchronized environment with no external HomeCare or model configuration, **When** the contributor starts the service and calls `GET /health`, **Then** it returns HTTP 200 with JSON `{"status":"ok"}` once the local process can serve requests.
3. **Given** an incompatible runtime or a stale dependency lock, **When** the documented verification path runs, **Then** it fails with a diagnostic instead of silently substituting another runtime or rewriting the lockfile.

### User Story 2 - Verify changes locally and in CI (Priority: P1)

A contributor and reviewer can reproduce the same checks and see evidence that the health behavior is covered.

**Why this priority**: The next feature needs a reliable way to detect regressions.

**Independent Test**: Review the recorded RED and GREEN outcomes for the new health test and compare the documented checks with a CI run for the same revision.

**Acceptance Scenarios**:

1. **Given** the health test on the baseline without the route, **When** the test runs before the health implementation, **Then** it fails for missing health behavior. **When** the implementation is present, **Then** the same test passes.
2. **Given** the final revision, **When** local checks and CI run, **Then** each uses the pinned runtime and locked environment and reports successful lint, format check, type check and unit tests. Any failed check makes the CI job fail.

### Edge Cases

- A stopped service or an occupied local port cannot produce a successful response from this service. The README identifies the start, request and stop steps.
- Missing HomeCare URLs, database settings, model credentials or other downstream configuration do not prevent this process-only health check.
- Local caches may speed up verification. A clean checkout with documented prerequisites remains sufficient to recreate the baseline.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** — Pin Python 3.12.16 locally and in CI. Acceptance requires evidence that CI provisioned that exact patch.
- **FR-002** — Provide a uv project and committed `uv.lock`. Document locked synchronization that fails on drift. Limit direct dependencies to the local FastAPI service, its launch path and the required checks.
- **FR-003** — Provide one minimal FastAPI application launched through a documented local command. `GET /health` returns HTTP 200 and `{"status":"ok"}` for process liveness only. It makes no downstream calls and conveys no HomeCare, persistence or model readiness.
- **FR-004** — Add the health behavior test before the route and retain observable RED → GREEN evidence. Run the full F01 unit suite with Pytest and require Ruff lint, Ruff format check and Pyright type check to pass.
- **FR-005** — Provide CI verification for the same pinned runtime, locked sync and four checks used locally. Verify with a recorded CI run for the feature revision before acceptance.
- **FR-006** — Provide a README covering prerequisites and clean-checkout setup, start, health request, expected result, checks and stop instructions.
- **FR-007** — Keep startup and checks usable without credentials. Committed changes contain no credentials or environment secrets and are confined to the AI repository. Preserve approved documentation and existing Spec Kit artifacts.
- **FR-008** — Limit F01 to the service foundation. Agents, provider calls, persistence, migrations, domain tools, authentication, Java, Android, research tooling and research write enablement are deferred.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** — One fresh checkout with documented prerequisites synchronizes successfully, uses the same interpreter version as CI and leaves the dependency lock unchanged.
- **SC-002** — One documented local startup and health request returns the specified response without downstream configuration or calls.
- **SC-003** — The same health behavior test records one meaningful failure before the route and a pass after it. All four local checks and their CI equivalents pass on the accepted revision.
- **SC-004** — A reviewer can follow the README from clean checkout through shutdown and verify zero committed credentials, cross-repo changes or research write enablement.

## Assumptions

- The local uv-managed Python 3.12.16 interpreter is available. Verify provisioning of the selected patch on the CI runner in planning. Tool and package versions beyond the interpreter remain planning decisions.
- A process-only health endpoint is sufficient for this foundation. Reachability of integrated HomeCare and model systems belongs to later features.
- Constitution IX governs RED → GREEN and verification. X limits this slice and dependencies. XI and XII govern secret handling and the research write boundary. [Ratified constitution](../../.specify/memory/constitution.md) · [F01 catalog](../../docs/planning/feature-catalog.md).

