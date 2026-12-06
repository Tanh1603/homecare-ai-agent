# Tasks: HomeCare AI Service Foundation

**Input**: `spec.md`, `plan.md`

## Phase 1: Characterization

- [X] T001 [US1] Add HTTP path/envelope, DTO/page validation, conversation idempotency/native-history, toolset, client-boundary, and safe-reference coverage; initial baseline had zero discovered tests.

## Phase 2: Package Boundaries

- [X] T002 [US1] Move fixed REST clients to `src/homecare_ai/clients/homecare/`; validate response DTOs/pages and keep client imports one-way.
- [X] T003 [US1] Move trusted per-run context to `agents/context.py`, structured outputs to `agents/outputs.py`, and safe refs/projection/evidence to `tools/`.
- [X] T004 [US1] Move persistence to `conversation/repository.py`; preserve CAS/replay and persist native Pydantic AI history.
- [X] T005 [US1] Register shared read tools with native `FunctionToolset`; preserve primary B/C/D capability parity and worker scopes.
- [X] T006 [US1] Move request correlation to `observability.py`; remove unused telemetry modules and empty demo/research implementation files.

## Phase 3: Verification and Delivery

- [X] T007 [US1] Update `README.md` and `architecture.md` to describe implemented modules and verified blockers.
- [X] T008 [US1] Run `pytest`, Ruff, Pyright and `alembic history`; record exact results and do not apply migrations.
- [X] T009 Commit only the verified F01 foundation paths, leaving unrelated staged paths untouched.

## Verification evidence

- `pytest`: 14 passed.
- `ruff check .`: all checks passed; `ruff format --check .`: 85 files already formatted.
- `pyright`: 0 errors, 0 warnings, 0 informations.
- `uv lock --offline --check`: resolved 54 packages with no lock changes required.
- `alembic history`: `<base> -> 0001_conversations (head)`; no migration applied.
- `scripts/ollama_smoke.py`: local `qwen3.5:9b` synthetic tool call and structured output passed; 0 external API calls.
