# HomeCare AI Assistant — Demo Runbook & Thesis Evidence Pack

**Date:** 2026-12-15  
**Branches:**
- `homecare-ai-agent`: `feat/ai-quality-ux-hardening` (base `dev` @ `7c91ba4`)
- `homecare-mobile`: `feat/customer-ai-assistant` (base `develop` @ `319b861`)
- `homecare-api`: `feat/review-rating-integration` @ `fbd0152` (existing `ai-service-route` in `gateway-service/application.yml` reused without changes)
- `homecare-web`: `develop` @ `c571202` (no changes required)

## 1. System Ownership & Architecture

```mermaid
flowchart LR
    Android["Customer Android (Compose + OkHttp SSE)"] -->|JWT + Last-Event-ID| GW["Spring Cloud Gateway (/api/v1/ai/**)"]
    GW -->|X-Internal-Gateway-Secret + JWT| AIAPI["FastAPI AI API"]
    AIAPI -->|Owner-scoped CRUD + Outbox| AIPG["PostgreSQL (ai_db)"]
    AIAPI -->|Authorized Read Tools| GW
    AIPG -->|Outbox Relay| RMQ["RabbitMQ"]
    RMQ --> AIW["AI Worker (Verified Stream Writer)"]
    AIW -->|Ordered Events| REDIS["Redis Streams"]
    REDIS -->|SSE Replay & Live| AIAPI
```

### Authoritative Ownership Boundaries
- **Java Microservices:** Identity, authorization, resource ownership, offerings, eligibility, bookings, quotations, orders, payments, warranties, maintenance mutations, reviews.
- **Python AI Agent:** Conversation orchestration, Vietnamese intent resolution, read-only tools, deterministic evidence & `ui_blocks` construction, verified prefix streaming, SSE replay, evaluation.
- **Android Customer App:** Presentation, role-scoped `AiChatViewModel` (cleared on logout/account switch), frozen `message_id` idempotent submission, numeric Redis Stream ID SSE cursoring, cooperative cancellation, closed-whitelist native workflow handoff.

## 2. Conversation / Run State & SSE Sequence

```mermaid
sequenceDiagram
    participant U as Customer Android
    participant G as Gateway
    participant A as AI API
    participant W as AI Worker
    participant R as Redis Streams

    U->>G: POST /api/v1/ai/conversations/{id}/runs (message_id, expected_version)
    G->>A: Forward JWT + X-Internal-Gateway-Secret
    A-->>U: 202 Accepted (run_id, version, status=QUEUED)
    U->>G: GET /runs/{run_id}/stream (Accept: text/event-stream, Last-Event-ID)
    G->>A: Stream proxy (no buffering)
    W->>R: status=RUNNING -> delta(text) -> done(version, ui_blocks)
    R-->>U: SSE frames (deduplicated by numeric Redis Stream ID)
    Note over U,A: On Stop -> POST /runs/{run_id}/cancel -> authoritative terminal state
```

## 3. Reproducible Demo Story (DEV Environment)
1. **Customer Home:** Open Customer APK → verify 5 bottom tabs, collapsing header, and `Trợ lý HomeCare AI` entry card above service categories.
2. **Welcome & Clarification:** Tap `Trợ lý HomeCare AI` → tap `Kiểm tra bảo hành` or type `"Kiểm tra bảo hành máy lạnh nhà tôi"` → AI returns verified `device_choice` cards if multiple ACs exist → tap a device card (`turn_type="selection"`, opaque `selected_ref`).
3. **Service Discovery & Native Handoff:** Ask `"Tìm dịch vụ vệ sinh máy lạnh"` → AI streams verified answer + `service_card` with real provider rating (`HcInlineRatingBadge`) and price → tap `Xem dịch vụ` → opens native `ServiceDetailScreen` → book via authoritative Java Booking workflow.
4. **History & Recovery:** Tap History icon → select previous conversation → restores transcript + `ui_blocks` (and reconnects if an active run is in flight).
5. **Lifecycle Close-out (Staged DEV Data):** Organization assigns technician on Web Portal → Technician executes on Technician APK → Customer submits review → Rating updates on Provider/Product cards.

## 4. Deferred / Blocked Scope (Honest Reporting)
- **Java `ActionProposal` & approval-ledger protocol:** Not implemented in this milestone; AI remains read-only + native Android workflow handoff. Scored AI-executed write experiments remain **BLOCKED** pending Java action-protocol approval.
- **Live Gemini evaluation (`scripts/eval_live_test_gemini.py`) & live DEV E2E SSE smoke test:** Requires active DEV Docker stack + authorized Gemini API key; marked **UNVERIFIED / BLOCKED** in offline test runs and must be executed against live DEV/TEST runtime before thesis defense.
