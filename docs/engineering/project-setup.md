# Phase 03 project setup

**Lifecycle rebaseline:** Keep the existing one-service Python foundation and add modules only when a verified F02–F10 slice needs them. The isolated environment must support independent Organization/Technician test actors, complete Manual paid repair, fixture reset and evidence export. Render Compose configuration through the F02 preflight without exposing expanded credentials.

**Existing checkout.** The independent AI repository contains documentation, the phase prompt and a working Spec Kit 1.4.3 Codex skills installation with the PowerShell resolver. Application bootstrap and dependency locking are pending. Local CLI discovery found `specify`, `uv` and a Python 3.15 executable on PATH. Verify Python 3.12 availability before bootstrap.

## Minimal stack and layout

| Group | Required boundary | Validation before locking |
| --- | --- | --- |
| Platform | Python 3.12, one FastAPI app and one ASGI server | Pin Python and server choice in the approved bootstrap. Uvicorn is the proposed server. |
| Runtime | Pydantic v2, Pydantic AI, HTTPX, SQLAlchemy, Alembic, PostgreSQL driver | Select the smallest Pydantic AI provider extra and one SQLAlchemy-compatible driver after validation. Exact versions, provider and model are open. |
| Development | uv, Pytest, Ruff and Pyright | Use one lockfile. Verify the selected Pyright runner in CI. |
| Research | Shared app contracts, reset operator and evidence export | A distinct research dependency group is warranted when a runner needs extra dependencies. An evaluation library and a telemetry exporter remain candidates. |

Plan `pyproject.toml` and `uv.lock`, one `src/homecare_ai/` package and `tests/`. Add modules for HTTP entry, typed configuration and the first feature when they gain behavior. Add Alembic configuration and its first migration with the first persisted entity. Add `research/` with the first runner and `specs/` through the feature workflow. FastAPI settings and request validation use Pydantic models. Select a settings package or JWT library only when the corresponding need and platform contract are verified. [uv lock and sync reference](https://docs.astral.sh/uv/concepts/projects/sync/).

## Environment and operations

Use the existing HomeCare app and infrastructure Compose definitions as topology references. They use PostgreSQL, Redis, RabbitMQ and an explicitly named `homecare-shared` network. Inspect effective names, ports, volumes and external services before wiring AI. Parameterize or override shared names in the isolated research stack and prove isolation in the deployment spike. Use a separate AI database and role. Restrict Alembic to AI ownership. Compose should expose only the routes required by Gateway. Manual remains independent of AI readiness. [Audit evidence](../discovery/core-audit.md).

Proposed configuration keys are `HOMECARE_ENVIRONMENT`, `AI_DATABASE_URL`, `HOMECARE_GATEWAY_URL`, `MODEL_ID`, and bounded timeout/poll settings. Validate environment and URLs before startup. Inject secrets through approved local or CI secret stores. Store only empty examples in the repository. Keep research writes disabled until the readiness gate passes. Expose liveness for the process and readiness for required AI dependencies. Log stable event names, correlation IDs and safe status codes. [Data ownership](../architecture/data-ownership.md).

## Bootstrap order after approval

1. Apply the ratified constitution to approved feature work. Spec Kit initialization, template resolution and constitution ratification are complete.
2. Confirm Python 3.12, then define the package and resolve the minimal dependency groups. Commit the reviewed lock alongside dependency changes when authorized. Future CI checks use `uv sync --locked`, then invoke Ruff lint/format checks, Pyright and Pytest in that environment.
3. Introduce the first runnable slice with a health endpoint, fake model/HTTP transport for tests, and a smoke check. Add the first AI migration when a persistence slice needs it. Verify migrations on disposable PostgreSQL. Keep core migrations under the owning repository.
4. Add a separate integration job when the stack and credentials exist. Keep fast tests offline. Capture run references and exit status. On failure, restore the previous locked environment and disable the AI route if needed. Back out AI-only schema changes using a reviewed reversible migration or restore point, preserving domain state.

## Spec Kit status

Phase 03 engineering documentation is approved and constitution v1.0.0 was ratified on 2026-12-02. The plan template derives its Constitution Check from the current constitution. The tasks template requires behavior checks for runtime changes under Principle IX. The spec and checklist templates can capture acceptance and review evidence. Bootstrap and spikes remain pending. [Ratified constitution](../../.specify/memory/constitution.md).
