# Tasks – F01 Reproducible Python Service Foundation

**Feature** — [Spec](spec.md) · [Plan](plan.md) · [Exact commands](quickstart.md). The owner authorized local T001–T008 and approved the [foundation checklist](checklists/foundation.md) on 2026-12-02. T009 requires separate publication authorization. T010 follows T009.

## Format

Each item names its dependency, files, command or review procedure, expected evidence and requirement coverage. Paths are relative to the AI repository. Work in order for reproducible evidence.

## Phase 1 – Setup

- [x] T001 Create the minimal project in `.python-version`, `.gitignore` and `pyproject.toml`. Use the exact approved interpreter and direct dependencies from the plan, a minimal src package build declaration, and Ruff/Pyright/Pytest config as needed. Verify uv, Node, npm and the installed exact interpreter using [locked setup](quickstart.md#locked-setup-and-checks). In the authorized implementation, run `uv lock --python 3.12.16 --no-python-downloads` once to create `uv.lock`. **Depends:** implementation approval. **Evidence:** tool versions, dependency rationale, recorded committed-intent lock hash. [FR-001, FR-002, FR-007, FR-008]

## Phase 2 – Foundational

- [x] T002 [US1] Add the importable baseline app in `src/homecare_ai/__init__.py` and `src/homecare_ai/main.py` without the health route. Run `uv lock --check --python 3.12.16 --no-python-downloads`, `uv sync --locked --python 3.12.16 --no-python-downloads` and `uv run --no-sync python -c "from homecare_ai.main import app; print(type(app).__name__)"`. Run the exact runtime assertion from quickstart. **Depends:** T001. **Evidence:** import succeeds, runtime is 3.12.16, and lock hash is unchanged. This scaffold supplies no F01 HTTP behavior. [FR-001, FR-002, FR-003]

## Phase 3 – US1 clean checkout and health

- [x] T003 [US1] Add `tests/test_health.py::test_health_liveness` before adding the route. Assert HTTP 200 and exact decoded JSON. Run `uv run --no-sync pytest -q tests/test_health.py::test_health_liveness`. **Depends:** T002. **Evidence:** one collected test with HTTP assertion showing observed 404. Fix unrelated setup errors and rerun before proceeding. Save the command, exit code and output. [FR-003, FR-004, SC-003]
- [x] T004 [US1] Implement only `GET /health` in `src/homecare_ai/main.py` per the [contract](contracts/health.md). Rerun the exact T003 command without changing the test. **Depends:** captured RED in T003. **Evidence:** the same test passes and the route makes no downstream calls. [FR-003, FR-004, SC-002, SC-003]

## Phase 4 – US2 quality checks and delivery evidence

- [x] T005 [US2] Run the locked local sequence in [quickstart](quickstart.md#locked-setup-and-checks) on `src/`, `tests/`, `pyproject.toml` and `uv.lock`. **Depends:** T004. **Evidence:** all four commands exit zero, tool versions captured and lock hash unchanged. Keep runtime and quality config changes within F01. [FR-001, FR-002, FR-004, SC-003]
- [x] T006 [US2] Exercise [negative preflight](quickstart.md#negative-and-remote-evidence) in disposable environments using `pyproject.toml` and `uv.lock` copies. Run exact no-download interpreter discovery with only an incompatible runtime, then lock freshness and locked sync with stale metadata as separate cases. **Depends:** T005. **Evidence:** intended nonzero diagnostics, stop-before-sync for incompatible/stale preflight, unchanged lock hash and unchanged package inventory for the existing disposable environment. [FR-001, FR-002, SC-001]
- [x] T007 [US1] Add `README.md` with clean-checkout prerequisites, exact local quality commands, startup, liveness request and shutdown. Perform the [owned-process smoke](quickstart.md#owned-process-startup-and-shutdown). **Depends:** T004/T005. **Evidence:** record the PID, OS-selected port, exact response from that launch, shutdown and connection failure after exit. [FR-003, FR-006, SC-002, SC-004]
- [x] T008 [US2] Add `.github/workflows/ci.yml` with a single read-only Ubuntu 24.04 x64 job, exact CPython/uv pins, and the fail-fast command sequence from quickstart. Review trigger and command equivalence. **Depends:** T005/T006/T007. **Evidence:** workflow and parity review. Actual CI remains T009. [FR-001, FR-002, FR-004, FR-005]
- [ ] T009 [US2] Verify a clean checkout of the accepted revision using `README.md`, `uv.lock` and `.github/workflows/ci.yml`. Run locked local checks and smoke from that checkout and collect GitHub Actions logs for the same SHA. Follow [remote evidence](quickstart.md#negative-and-remote-evidence). **Depends:** T008, agreed GitHub remote, revision publication authorization and CI access. **Evidence:** clean checkout, unchanged tracked lock, successful startup/shutdown and successful exact-SHA CI run with provisioning and all check logs. Record a blocker if authorization or evidence is unavailable. [FR-001–FR-006, SC-001–SC-004]

## Final review

- [ ] T010 Review T001–T009 evidence, `git status --short` and the final revision diff in the AI repository. Review touched files for credentials and scope. Confirm phases and cross-repo status against the [constitution](../../.specify/memory/constitution.md), [plan](plan.md) and feature approval. **Depends:** T009. **Evidence:** requirement coverage, passing accepted-revision results, no committed secrets, AI-only changes and no research write enablement. [FR-007, FR-008, SC-004]

## Dependencies & Execution Order

T001 → T002 → T003 → T004 → T005 → T006/T007 → T008 → T009 → T010. T006 uses a disposable copy and can run independently of README editing after T005. Do not combine T003 and T004 into one evidence checkpoint.

## Local implementation evidence

| Tasks | Observed result on 2026-12-02 |
| --- | --- |
| T001–T002 | Python 3.12.16, uv 0.13.8. Lock resolved 27 packages. Locked sync built and installed the editable src package with the exact `uv_build==0.13.8` build requirement. FastAPI import succeeded. |
| T003–T004 | `uv run --no-sync pytest -q tests/test_health.py::test_health_liveness` exited 1 with the collected test failing at HTTP 404 versus expected 200. It exited 0 with one pass after adding the route. The test SHA-256 was identical on both runs: `DFFD374548F84190E1551489D4FFD7236C6D66DAA89C3D6A275BC760461ABF67`. |
| T005 | Locked sync and exact runtime assertion exited 0. Ruff lint passed and all three Python files were formatted. Pyright 1.1.414 reported zero errors and warnings. Pytest passed one test with one Starlette warning about HTTPX. Lock SHA-256 before and after was `6C5E1BAE9CF42D1113E7B7EB4C6ABA13B2DD594C2946C4C070137BC855A111D2`. |
| T006 | A search restricted to Python 3.15.2 rejected 3.12.16 with exit 2 and created no environment. Stale lock check and locked sync each exited 1 with the stale-lock diagnostic. The lock hash and preflight inventory were unchanged. Fresh failed sync left zero packages installed. |
| T007 | Uvicorn PID 6668 served `127.0.0.1:62891` and returned HTTP 200 with `{"status":"ok"}`. Ctrl+C produced shutdown and exit logs for the same PID. A repeat connection failed with curl exit 7. |
| T008 | Static inspection verified the same 12 commands in order, read-only permissions and three SHA-pinned GitHub Actions. Dependency and secret review found no blocking issue. Actual remote CI remains T009. |

Review noted that FastAPI's framework-provided documentation endpoints are enabled. The only application-defined route is `/health`. The HTTPX deprecation warning is advisory under the approved lock. T009 needs an authorized published revision and its CI result. T010 follows T009.
