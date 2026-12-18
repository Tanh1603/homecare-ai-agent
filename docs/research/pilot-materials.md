# Usability Pilot Materials (`MANUAL` vs `AI_ASSISTED`)

> **Status:** Ready for Human Pilot (`PENDING HUMAN PARTICIPANTS`). Use exclusively with synthetic DEV accounts and fixtures; never record real customer credentials, payments, or PII.

## 1. Participant Information & Consent Summary

- **Purpose:** Evaluate task effectiveness, interaction efficiency, and user satisfaction (ISO 9241-11:2018) of HomeCare's unified Multi-Agent Hybrid AI Assistant (`AI_ASSISTED`) compared to traditional manual navigation (`MANUAL`).
- **Duration:** ~30–40 minutes (briefing, practice, 2 counterbalanced condition blocks, SUS & feedback).
- **Privacy:** All sessions use synthetic accounts. No raw prompts, replies, phone numbers, or personal addresses are exported in telemetry (`ai_study_telemetry_events`). Participation is voluntary and may be stopped at any time.
- **Consent:** Participant signs/confirms before the facilitator starts `StudySessionRegistry.start(sessionId, taskCode, condition)`.

## 2. Counterbalancing

Alternate participant order to mitigate learning effects:
- Odd participants: `MANUAL` → `AI_ASSISTED`
- Even participants: `AI_ASSISTED` → `MANUAL`

## 3. Comparable Paired Tasks (T01–T08)

*(AI-exclusive multimodal image diagnosis is evaluated separately as an exploratory/technical check, not in the paired comparison.)*

| Task | Objective | Authoritative Verification | Max Window |
|---|---|---|---|
| **T01** | Find appliance warranty expiration date | Compare answer to fixture `warranties` table | 3 min |
| **T02** | Find next maintenance due date for a device | Compare answer to `maintenance_schedules` | 3 min |
| **T03** | Enable a maintenance reminder | Read back `reminder_enabled = true` in `household_db` | 3 min |
| **T04** | Create a simple maintenance schedule (title, cadence, due date) | Read back single persisted row in `maintenance_schedules` (no duplicates) | 4 min |
| **T05** | Find a suitable repair/cleaning service | Compare selected offering to `provider_db` | 3 min |
| **T06** | Create a service booking | Read back created `booking_id` and status in `booking_db` | 5 min |
| **T07** | Review an existing quotation | Confirm quotation screen opened and verified status reported | 4 min |
| **T08** | Review/plan maintenance across multiple devices | Compare proposed/created schedules to `maintenance_schedules` | 5 min |

## 4. Facilitator Checklist

- [ ] Reset DEV fixture to baseline snapshot before session.
- [ ] Verify `homecare-api` (`./dev.sh all`), `homecare-ai-agent` (API + Worker), and `emulator-5554` are healthy.
- [ ] Start study session with `MANUAL` or `AI_ASSISTED`; verify `StudySessionRegistry.clear()` runs on logout/switch.
- [ ] Collect SUS (10 items, 1–5 Likert) after each condition block.
- [ ] Export telemetry JSON and run `uv run --no-sync python scripts/evaluate_study.py --input export.json --outcomes outcomes.json --sus sus.json`.
