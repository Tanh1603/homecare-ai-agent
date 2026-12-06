# Feature Specification: HomeCare AI Service Foundation

**Feature Branch**: `feat/config`

**Created**: 2026-12-06

**Status**: In Progress

**Input**: Refactor request in `docs/architecture.md` and the owner-provided architecture brief.

## User Scenarios & Testing

### User Story 1 - Maintainable AI service boundaries (Priority: P1)

As an AI service developer, I need each module to own one clear responsibility so I can extend customer lifecycle support without duplicating business logic or weakening Java authority.

**Why this priority**: The current foundation has runtime, client, tool and conversation code but lacks tests and has imports crossing the intended layer boundaries.

**Independent Test**: Run the unit suite, type checking and linting after moving modules; verify the same client, conversation and B/C/D behavior through the canonical modules.

**Acceptance Scenarios**:

1. **Given** a customer read tool call, **When** the agent invokes it, **Then** the tool validates model-facing input, calls a typed HomeCare client and returns safe evidence without exposing Java identifiers.
2. **Given** conditions B, C or D, **When** the shared runtime is built, **Then** B has equivalent business tools and C/D share one orchestration configuration that differs only in worker role instructions.
3. **Given** a persisted conversation turn, **When** it is claimed or replayed, **Then** owner scope, optimistic versioning and identical-message idempotency remain enforced.

### Edge Cases

- Reusing a message ID with different content conflicts; the original result remains unchanged.
- Invalid or unavailable Gateway data remains distinct from an empty result.
- Missing verified actor or Java action contract does not create an unauthenticated route or simulated business success.
- Existing staged Git changes remain untouched until the refactor's scoped commit.

## Requirements

### Functional Requirements

- **FR-001**: The application MUST keep FastAPI, agent orchestration, tools, typed HomeCare REST clients, conversation persistence and shared database setup in distinct modules.
- **FR-002**: Tools MUST remain native Pydantic AI functions and MUST not create HTTP clients, engines or models.
- **FR-003**: HomeCare clients MUST own fixed REST paths, bounded transport, response envelopes and DTO validation; they MUST NOT import agent or conversation code.
- **FR-004**: The runtime MUST preserve A Manual independence and equivalent B/C/D business capabilities; C/D MUST differ only by worker role instructions.
- **FR-005**: Conversation persistence MUST preserve owner scope, optimistic versions and idempotency for identical message IDs and content.
- **FR-009**: Conversation turns MUST persist native Pydantic AI message history and replay it through `ModelMessagesTypeAdapter`; user/reply text reconstruction is not an agent-history format.
- **FR-006**: Java MUST remain the authority for domain rules, authorization, transactions and action outcomes.
- **FR-007**: The refactor MUST remove unused empty or wrapper-only modules while retaining required package markers and existing behavior.
- **FR-008**: The refactor MUST NOT add an AI conversation route, action executor or research write path without verified Gateway identity and actual Java contracts.

### Key Entities

- **Agent context**: Trusted per-turn dependencies, authenticated actor scope, typed clients and run-local evidence.
- **Conversation**: AI-owned owner-scoped record with condition and optimistic version.
- **Turn**: Idempotent customer message, reply and usage record.
- **Tool evidence**: Safe, bounded result referenced by an opaque run-local ID.

## Success Criteria

### Measurable Outcomes

- **SC-001**: All tests present in the repository complete successfully after the refactor.
- **SC-002**: Pyright and Ruff report zero errors for `src/` and migration code.
- **SC-003**: Source imports form a one-way dependency from FastAPI/conversation/runtime/tools to typed clients; clients do not import tool or agent modules.
- **SC-004**: Every non-package source file in the application contains implemented behavior; no empty speculative feature modules remain.
- **SC-005**: Completed turns round-trip native Pydantic AI messages through the conversation repository without rebuilding history from rendered text.

## Assumptions

- `AI_DATABASE_URL` remains the setting for AI-owned SQLite development and PostgreSQL deployment.
- HomeCare Java read routes already verified in `docs/discovery/api-capability-matrix.md` remain unchanged.
- The Gateway scoped identity exchange and Java `/research-actions` API are not present in current source; chat ingress and mutations remain out of this foundation change.
- Study writes remain gated by formal D-10/G1/G2 reconciliation and runtime sign-off.
