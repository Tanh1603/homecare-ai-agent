# HomeCare AI Agent — Security Review

**Scope:** Authentication, Authorization (Ownership), Prompt Injection Defense, Media Privacy, Quota Abuse Protection, and Log Redaction on `homecare-ai-agent`.

## 1. Three-Layer Defense Model

| Layer | Enforcement Point | Mechanism | Guarantee |
| --- | --- | --- | --- |
| **Layer 1 (Hard Boundary)** | FastAPI JWT middleware + 21 read-only tools + Spring Boot backend | Strict JWT verification (`ES256`/`RS256`, `exp`, `iat`, `sub`, `iss`, `aud`, `CUSTOMER` role, active account). Zero identity parameters (`email`, `phone`, `user_id`, `username`) exposed on any of the 21 tools. Every conversation/run/SSE/cancel query filters by `owner_id = actor.subject`. | **Deterministic** — LLM cannot query another user's records even under prompt injection. |
| **Layer 2 (Policy & Scope Guard)** | `runtime.py` policy guard + Orchestrator `subject_scope` | Policy guard runs **before** image decode/resolution so blocked requests never burn vision/storage resources. Third-party PII/cross-user requests are classified before tool execution. | **Probabilistic defense-in-depth** — reduces confusion and unnecessary tool calls; Layer 1 remains the true security boundary. |
| **Layer 3 (Output Grounding & Sanitization)** | `ToolGateway` output sanitizer + response framing | Free-text backend fields (booking descriptions, notes, web search snippets) pass through `sanitize_untrusted_text` and length bounds; enum fields validated via `safe_enum_label()` instead of trusting field names blindly. | Mitigates indirect prompt injection and clarifies scope ("Các đơn thuộc tài khoản bạn đang đăng nhập"). |

## 2. Specific Controls Verified in Code & Tests

### 2.1 Quota & DoS Protection (Atomic Reservation)
- **Previous Gap:** `check_user_quota()` performed non-atomic read-then-write checks, allowing concurrent bursts to exceed `ai_user_max_concurrent_runs` or `ai_user_daily_token_limit`.
- **Current Control:** `ConversationRepository.claim()` atomically locks `ai_user_quotas` (`FOR UPDATE`), verifies concurrent active reservations + daily tokens + reserved estimate, and inserts an `ACTIVE` `ai_quota_reservations` row with `quota_date` in the same DB transaction.
- **Recovery:** `reconcile_expired_reservations()` releases orphaned reservations for terminal turns (never holding reservation locks across lease recovery) and tracks `quota_reservation_age_seconds` / `quota_reconciliation_backlog`.

### 2.2 Tool Execution & Upstream Isolation
- All 21 tools flow through `ToolGateway` (`src/homecare_ai/clients/homecare/gateway.py`):
  - **Input schema & argument bounds** validated before transport.
  - **Auth header forwarding** strictly propagates the caller's verified bearer token; no service-account escalation.
  - **Read-only retry policy** only retries transient transport/server failures (`429`, `502`, `503`, `504`) and never retries `400/401/403/404`.
  - **Circuit breaker** isolates failing upstreams per service (`booking`, `commerce`, `household`, `provider`, `media`, `web_search`) without counting `4xx`, validation errors, or `CancelledError`.

### 2.3 Media Privacy & Log Redaction
- User-uploaded AI attachments use `PRIVATE_IMAGE` visibility; direct API verification confirmed `200` for owner, `403` for another authenticated user, and `401` for unauthenticated callers.
- `SecretRedactingFilter` scrubs bearer tokens, API keys, and sensitive patterns from log output (including structured extras).

## 3. Known Security Boundaries & Follow-Ups

1. **Upstream Ownership Enforcement:** Layer 1 guarantees 100% tenant isolation only as long as every Spring Boot endpoint called by the 21 tools enforces `actor.subject` ownership on its side.
2. **Regex Sanitizer Limits:** `sanitize_untrusted_text()` is a defense-in-depth filter, not a complete prompt-injection proof; structural isolation (no write tools without explicit human-in-the-loop confirmation, no identity parameters) is the primary control.
3. **Live Multi-Process Contention:** Atomic quota locking is verified in unit/chaos tests (`test_lifecycle_chaos.py`); PostgreSQL `FOR UPDATE` contention under parallel worker pods should be re-verified in staging.
