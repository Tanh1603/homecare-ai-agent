# HomeCare — Multi-Agent Hybrid Architecture (1 Orchestrator + 3 Specialists) Master Plan

**Date:** 2026-12-17  
**Branches (kept in place — no new PRs/commits without authorization):**
- `homecare-ai-agent`: `feat/ai-live-integration-evaluation` (PR #5)
- `homecare-mobile`: `feat/study-telemetry-integration` (PR #27)
- `homecare-api`: `feat/maintenance-schedule-idempotency` (PR #42)

## Phase Checklist

- [x] **Phase 01 — Remove legacy B/C/D experimental infrastructure**
  - Removed `AI_CONDITION`, `Mode`, `Condition`, `agent_condition`, `GENERALIST`, `worker_instructions`, and `Study A` / `Study B` naming.
  - Added forward-compatible Alembic migration `0005_nullable_legacy_condition.py` preserving all existing `ai_conversations` rows.
  - Kept `study_condition` (`MANUAL` | `AI_ASSISTED`).
- [x] **Phase 02 — Fixed 1 Orchestrator + 3 Specialist Agents**
  - `homecare_orchestrator` (direct `all_reads` + 3 delegation tools).
  - `diagnostic_agent` (symptoms, multimodal image, safety, no mutation tools).
  - `maintenance_planning_agent` (`device_reads`, 5 tools).
  - `service_lifecycle_agent` (`service_lifecycle_reads`, 16 consolidated tools).
- [x] **Phase 03 — Complete Hybrid Action & Native Handoff Hardening**
  - Java `REQUIRES_NEW` `TransactionTemplate` idempotency + 4-thread concurrency test.
  - AI `outputs.py` strict parent device binding, evidence-only `device_label`, no silent cadence default, reply-kind gating, `quotation_card.request_id`.
  - Mobile `rememberSaveable` drafts, frozen `RESULT_UNKNOWN`, key rotation on changed payload after `FAILED`, stale precheck, no silent `desiredEnabled = true`, `QuotationReview(requestId)`, `markHandoffBookingCompleted`.
- [x] **Phase 04 — Multimodal Diagnostic Agent (Backend + Card UI)**
  - In-memory validated base64 image attachment (`image/jpeg`, `image/png`, `image/webp`, <= 5 MB, magic-byte verified; never persisted in Redis/RabbitMQ/telemetry/history) passed via Pydantic AI `BinaryContent`.
  - `DiagnosticAssessment` + `diagnostic_card` UI block (backend + Android).
  - *Remaining:* Android gallery/camera picker widget & live multimodal Gemini E2E test with authorized synthetic image.
- [x] **Phase 05 — Multi-Device Maintenance Planning (Deterministic Engine)**
  - `agents/maintenance_planner.py` (`add_months` leap-year/month-end clamping, `build_multi_device_plan` excluding archived devices, overdue prioritization, missing-info without invented intervals).
  - *Remaining:* Editable multi-device checklist UI card in Android & live E2E multi-item partial-retry walkthrough.
- [ ] **Phase 06 — Full Native DEV Live Integration**
  - Requires running `./dev.sh all` (Java 8 services + Gateway), `pnpm dev` (Web), `uvicorn` + `worker` (AI), and interactive Customer/Technician emulator sessions without Docker.
- [x] **Phase 07 — Usability Pilot Preparation**
  - `docs/research/pilot-materials.md` (consent, counterbalancing, T01–T08 paired tasks, facilitator checklist).
  - Status: `PENDING HUMAN PARTICIPANTS`.
- [x] **Phase 08 — Reproducible Evaluation Tooling**
  - `scripts/evaluate_study.py` (TCR, Time on Task, interaction counts, SUS scoring, missingness reporting).
