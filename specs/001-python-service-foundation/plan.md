# Implementation Plan – F01 Reproducible Python Service Foundation

**Status** — Requirements and design approved. Local implementation T001–T008 authorized on 2026-12-02. T009 and T010 remain pending.
[Canonical specification](spec.md) · [Provisioning evidence](research.md) · [Validation quickstart](quickstart.md).

## Summary

Build the smallest runnable FastAPI service with process liveness, a reproducible local environment, and equivalent CI checks. Deliver one HTTP behavior through test-first development. No persisted data model applies. [Health contract](contracts/health.md).

## Technical Context

| Choice | Decision and justification |
| --- | --- |
| Interpreter and environment | Pin CPython 3.12.16 in `.python-version`, constrain project compatibility to the same patch, and provision the same patch on Ubuntu 24.04 x64 CI. Pin uv 0.13.8 locally and in CI for tool parity. Lock once during authorized implementation, then require locked sync and non-syncing check invocations. |
| Runtime | Direct dependencies FastAPI for routing and response handling, plain Uvicorn for launching the HTTP process. Use native features and the basic Uvicorn install. |
| Development | Pytest executes tests. HTTPX is the dev-only direct dependency used by FastAPI TestClient. Ruff supplies lint and format checks. Pyright uses existing Node and npm, with the engine version selected by the locked Python launcher. Keep launcher overrides off and verify tool availability before checks. |
| Packaging | Use one `src/homecare_ai` package with uv editable installation. Use `uv_build` as the build backend and record an exact compatible backend pin in the build requirements. It supplies the src-layout installation without a custom path bootstrap. |
| CI | One GitHub Actions workflow on Ubuntu 24.04 x64, with checkout, setup-python and setup-uv. Verify the exact Python patch with Python downloads disabled in uv. Use read-only job permissions, no project secrets, and the same command order as local. Select reviewed action revisions during approved implementation. |
| Scope | No agents, model calls, domain adapters, auth, databases, migrations, research tooling or Java/Android changes. F01 requires no research credentials or write enablement. |

## Constitution Check

- **IX** — T003 captures the health assertion failing with 404 before T004 adds the route. T004 reruns the same test unchanged. Local and accepted-revision CI evidence are required before acceptance.
- **X** — One app, one route, one behavior test, one lockfile and one CI job. A dependency must support a named F01 requirement.
- **I–VIII, XI–XII** — F01 opens no domain or research integration. Startup requires no secrets. T010 checks changed files and secret handling, and verifies that research writes remain disabled. [Constitution](../../.specify/memory/constitution.md).

## Project Structure

```text
.python-version
.gitignore
pyproject.toml
uv.lock
src/homecare_ai/__init__.py
src/homecare_ai/main.py
tests/test_health.py
README.md
.github/workflows/ci.yml
```

Keep smoke validation as documented commands using the standard library, the Uvicorn CLI and the existing shell. No additional runtime route or framework is required. [Quickstart](quickstart.md).

## Complexity Tracking

No constitutional exceptions. Local acceptance must include a clean source snapshot with tracked contents for the same intended revision. Negative version and stale-lock checks use a disposable copy. GitHub CI acceptance needs a configured remote with the workflow and a successful run for the exact accepted SHA. The current checkout has no commits or Git remote. Commit and remote publication require separate authorization. Hosts unable to provision 3.12.16 must report the failure for owner review and retain the approved pin.
