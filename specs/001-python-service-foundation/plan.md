# Implementation Plan: HomeCare AI Service Foundation

**Branch**: `feat/config` | **Date**: 2026-12-06 | **Spec**: `spec.md`

## Summary

Reorganize the current modular FastAPI/Pydantic AI service around model-facing tools, typed HomeCare REST clients, conversation persistence and shared runtime dependencies. Preserve behavior and defer ingress authentication and mutations until the Gateway and Java contracts are verified.

## Technical Context

- **Language**: Python 3.12.16
- **Dependencies**: FastAPI, Pydantic AI, HTTPX, SQLAlchemy, Alembic
- **Storage**: `AI_DATABASE_URL`; SQLite for local checks, PostgreSQL with psycopg for integrated environments
- **Existing source**: `src/homecare_ai/{agents,conversation,integrations/homecare,tools,telemetry}`
- **Verification**: `pytest`, Ruff, Pyright, Alembic history; do not apply migrations
- **Open runtime dependency**: no verified Gateway identity-exchange contract; no public chat router
- **Open domain dependency**: Java has no `/research-actions` route; no action executor

## Architecture

- `agents/` owns one model factory, output schema, trusted context, native message history and shared B/C/D runtime.
- `tools/` owns FunctionToolset registration, model-facing schemas, opaque refs, input checks and safe evidence projection.
- `clients/homecare/` owns fixed Java REST routes, bounded HTTPX transport, envelope/error mapping and Pydantic response/page validation.
- `conversation/` owns schemas, service, native message history and repository; `database.py` owns the engine/session factory.
- `observability.py` holds request correlation. Remove unused telemetry helpers and empty research/demo placeholders.
- Keep FastAPI lifecycle wiring small. Do not add placeholder auth, router or action files.

## Constitution Check

- Java remains the authority for authorization, eligibility, transactions and outcomes.
- Manual remains independent of AI startup and identity remains outside model arguments.
- B/C/D share tools/model/output/budgets; C/D vary only through worker role instructions.
- Formal D-10/G1/G2 gates continue to block research writes.
- No migrations are applied; only schema discovery is verified.
- Preserve staged unrelated changes and commit only the verified AI foundation scope.

## Module Moves

| Current | Target | Responsibility |
|---|---|---|
| `agents/contracts.py` | `agents/outputs.py` | Structured agent outputs and deterministic rendering |
| `integrations/homecare/client.py` | `clients/homecare/client.py` | Bounded transport, Gateway envelope and error mapping |
| `integrations/homecare/{household,provider,booking,review}.py` | `clients/homecare/*` + `tools/*` | Fixed endpoints and DTO validation move to clients; refs and safe projection move to tools |
| `integrations/homecare/__init__.py` | `agents/context.py` | Per-run trusted dependencies and bounded evidence |
| `conversation/store.py` | `conversation/repository.py` | Owner-scoped DB reads, CAS, idempotency and native history |
| `agents/runtime.py` tool lists | `tools/toolsets.py` | Shared native FunctionToolset registration |
| `telemetry/tracing.py` | `observability.py` | Correlation context used by FastAPI; remove unused telemetry modules |

Remove dead `telemetry/usage.py`, `redaction.py`, `export.py`, empty prompt files, research/scripts placeholder files and redundant agent wrappers after checking callers. Keep real migrations, required package markers, docs and tests.

## Risks

- Module moves can leave stale imports in source, scripts or documentation; verify all references.
- Client changes must preserve fail-closed path checks, owner-bound references and envelope mapping.
- The app cannot expose customer chat or execute actions until Gateway and Java contracts are available.

## Rollback

Keep changes local until scoped verification passes. Revert only the scoped commit if a moved public module breaks a supported import.
