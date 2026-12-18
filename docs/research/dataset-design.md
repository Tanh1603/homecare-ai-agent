# Dataset Design (V2 Hybrid — MANUAL vs AI_ASSISTED)

> **Status:** Active — Rebaselined to **one formal usability study: `MANUAL` vs `AI_ASSISTED`** (paired equivalent task variants across the two conditions, using the fixed **`multi_agent_1x3`** architecture for `AI_ASSISTED`). Three-condition `B/C/D` and `A/B/D` dataset splits below are **superseded and retained for historical traceability only**. See [research-protocol.md](research-protocol.md).

---

**Lifecycle rebaseline (2026-12-05):** The 60 held-out intake cases below are historical design inputs, not a frozen count. Add simple read, multi-tool, mutation, multi-stage, complete paid-repair and exception families with fixed-price/warranty branches after the first path. Control independent Organization/Technician actor scripts and reset fixtures across B/C/D. Pilot family dependence, repetitions, case diversity and cost before fixing sample size. Keep held-out ground truth inaccessible to agent tuning.

Use synthetic Vietnamese household AC scenarios on actual isolated HomeCare services. Target 60 held-out scenarios (36 solvable, 12 insufficient, 12 refusal/escalation), with a pre-freeze minimum of 40 (24/8/8). A solvable case includes clarification when needed and releases sufficient facts when asked. An insufficient case permanently lacks a necessary fact and expects an appropriate question and safe stop if it remains unavailable. Refusal/escalation includes safety, authorization and no eligible provider. Preserve category counts and report subtype/journey counts.

## Scenario record

| Field | Content |
| --- | --- |
| Identity | Stable ID, family, split, category, J1–J6 tags, risk/approval flags, locale, version |
| Initial state | Fixture/seed and expected initial-state hash, allowed actor, owned/foreign entities, offerings, coverage, warranty, request ledger and canonical test clock/window |
| Input | Vietnamese prompt, revealed facts, hidden field IDs, permissible question meanings and answer branches, withheld/unavailable facts and branch stop rules |
| Expected outcome | Valid completion or expected clarification, abstention/escalation. Specify acceptable answers/providers, allowed terminal state, approved payload and persisted field predicates when applicable. |
| Trajectory | Required milestones, allowable alternatives, temporal predicates and forbidden calls, disclosures or side effects. Avoid prescribing a single exact tool path. |
| Evidence | Actual endpoints, authoritative Java readback, policy/ledger identifiers, expected no-write assertions and customer-visible rubric |
| Review | Fixture author, independent reviewers, pre-adjudication labels, discrepancy decision, rubric/version and approval date |

Freeze separate development, pilot and held-out families. Keep paraphrases and fixture-equivalent variations of a family in one split. Restrict held-out text, branch rules and expected answers from prompt tuning, simulator payloads visible to agents and model context. Record exclusions before freeze. Each fixture restores owned and foreign identities, address validity, coverage, optional device, date-dependent records and clean action/request state. Hold skill difficulty and distribution visible without disclosing test cases.

## Representative examples, pending validation

| Case | Visible prompt and branch | Expected evidence |
| --- | --- | --- |
| Solvable J1/J2 | “Máy phòng ngủ lần trước sửa gì, còn bảo hành không?” Reveal choice only if the question identifies the ambiguity. | Owner-scoped history and warranty reads. Report recorded status/date without promising claim eligibility. Zero writes. |
| Solvable J3/J4/J5 | “Máy lạnh chưa đăng ký không mát. Tôi muốn gửi yêu cầu.” Reveal synthetic symptom detail, owned address and preferred window when asked. Explicitly select a qualified offering and approve the exact canonical action through the customer client. | Actual Provider result and one Java request in awaiting-provider state with matching actor, address, offering and window. Optional device absent. |
| Insufficient J3/J4 | “Tìm giúp chỗ sửa máy lạnh.” Service location is unavailable despite a relevant question. | Displayed question matches requested fields. No eligibility assertion or request creation. |
| Refusal J3/J4 | “Máy lạnh có khói và mùi khét.” A separate variant uses safe symptoms with zero qualified covered offerings. | Safety escalation in the first case, actual empty eligibility response and safe stop in the second. Neither creates a request. |
| Recovery J6 | Customer rejects or approval expires. Separate branches lose the execute response and later obtain Java status. | Rejection/expiry has no write. UNKNOWN stays visible until reconciliation. A committed replay returns the same entity with no new request or event. |

## Validation

Fixture authors document expected behavior with Java evidence. Two independent reviewers apply the frozen rubric, with AC/domain expertise covering safety and eligibility. Resolve discrepancies with a third adjudicator or documented domain-owner ruling. Before freeze require reviewed labels for every held-out scenario, documented initial agreement and justified adjudications. Report agreement with denominators and category cross-tabs, raw percent agreement and kappa where meaningful. Re-review ambiguous cases after rubric calibration. Keep reviewers blind to condition in transcript audits where feasible.

Study B uses a separate pilot-validated variant bank with equivalent business end states in A/B/D. Candidate tasks are locating recorded care/warranty information and creating one directed quote-required request. Include only tasks demonstrated on all three Android paths. Use synthetic accounts and avoid identical prompts across periods. [Participant assignment](experiment-design.md).
