# Experiment Design (V2 Hybrid — MANUAL vs AI_ASSISTED)

> **Status:** Active (V2 Hybrid) — Rebaselined to **one formal usability study: `MANUAL` vs `AI_ASSISTED`**. The earlier Study A (`B`/`C`/`D` 720–1,080 runs) and three-arm `A/B/D` human study below are **superseded and removed from active formal requirements**. Internal `AI_CONDITION` (`B`/`C`/`D`) configurations remain in code for engineering compatibility only; **`B` (Single Primary Agent)** is selected as the stable `AI_ASSISTED` pilot configuration. See [research-protocol.md](research-protocol.md) for the active protocol.

---

*(Historical Phase 06 draft retained below for traceability only.)*

**2026-12-05 lifecycle rebaseline:** Pilot the complete service journey and independent external actor scripts before fixing scenario count, repetitions, budgets, reset cadence, reviewer time or participant tasks. The 720–1,080 intake-run and 18-participant workload estimates below are historical, not approved study targets. Study A compares B/C/D; Study B compares A/B/D in the same Android/backend. G1/G2/G3 still apply.

## Study A runner and controls

Run each held-out scenario in B/C/D × three repetitions × Natural/Equal Budget, totaling 720–1,080 scheduled runs. Assign modes and budget from trusted runner configuration. Block by scenario/repetition/budget and randomize interleaved condition order from a recorded seed. Before each run, restore and verify the versioned fixture and relevant Java/AI state and isolate queued work. Use the shared application interface via Gateway. A separate scripted customer client owns approval credentials for the same seeded subject and submits the exact action decision directly to Java.

The script matches the frozen requested_fields and exact visible question against approved semantic branches. Reveal only explicitly asked and available facts. On mismatch, record FIELD_TEXT_MISMATCH and apply a frozen neutral fallback with no hidden facts. Use the same parser and fallback for B/C/D. Keep research metadata out of dialogue and assistant context. Script acceptance, rejection and timeout branches against the canonical card.

Use the same provider/model/version/settings, tools, policies, task data and tuning allowance. C/D resolved configuration differs only in worker instructions. Natural Budget has a common loose safety ceiling and lets actual resource use vary with architecture. Equal Budget sets the same maximum task-wide metered token count for B/C/D, using the frozen accounting rule across orchestration, workers, turns, retries and resumption. Actual consumption can differ and early completion keeps its measured usage. Freeze limits and accounting in pilot. On exhaustion stop new actions, continue status-only reconciliation, and retain the outcome in the assigned denominator.

## Study B session and assignment

Recruit Vietnamese-speaking household appliance users or service coordinators, with practical Android familiarity. Aim for **18 completers** as a planning target, allowing each of six A/B/D permutations to pair with each of three cyclic task-variant rotations once. If resources are constrained, use complete blocks of six assignments where feasible and report imbalance. Freeze the recruitment ceiling, deadline and incomplete-session treatment before collection. This target supports counterbalancing and workload feasibility. It does not establish statistical power.

Use the same Android build and isolated HomeCare backend with equivalent fixture state, time limits, readable instructions and standard practice task for every condition. Each condition block provisionally has two equivalent tasks using rotated variants. Reset state before each task, hold facilitation constant and log prior app familiarity and sequence/period. Collect SUS and trust after each block. Manual must support all scored goals with the same authoritative end states. Pilot Android event parity. Obtain institution-required ethics review and informed consent before participant collection. Allow withdrawal, limit access, separate identity from pseudonymous task data, and freeze retention and deletion terms. Use synthetic identities and fixtures.

## Evidence pipeline

1. Assign trusted condition/variant and write manifest before reset. Record code, app and Java refs, schema/fixture/reset hashes, task/condition/prompt and renderer versions, request settings, budget, order, seed, rubric and dated pricing version.
2. Verify initial-state predicates through authorized reads. Run against actual HomeCare Java APIs and state. Join Android and runtime telemetry through Gateway/Java IDs. Capture raw tool intent in redacted form, validation decisions, arguments, accepted actions, retries, timings and token usage. Keep actor credentials outside export.
3. Read back authorized request and eligibility evidence. Read the AI action ledger for AI conditions only. Join timestamps for Java commit, evidence verification and customer-visible result. Record missing milestones and distinguish an instrument gap from participant abandonment or an observed failure. Attest zero side effects when required. Export immutable sanitized traces, results and missingness flags outside reset scope before the next run. Score automatically with deterministic predicates and route sampled judgments to human review. Sandbox stays development-only.

## Pilot, workload and freeze

Use disjoint dev/pilot cases, equal per-mode tuning allowance and matched candidate evaluation. Use pilot to choose model/settings, Natural/Equal limits, deadlines/clarification rules, non-intrusive logging and field mismatch fallback. Check reset and trace joins, valid/blocked writes under authorization, recovery, Manual parity and common Android event semantics. Exercise both studies end to end after applicable readiness and ethics prerequisites. Freeze comparison hierarchy, sample size, assignments, versions/hashes, rubric, task timeouts, budget caps, data handling and missingness rules before held-out collection. Gate on complete pilot joins for required evidence, no unexplained reset mismatch or approval bypass, validated tasks and accepted review capacity. Fix protocol defects on pilot data and rerun the pilot before freezing.

### Transcript audit and roadmap capacity

Before held-out runs, use a recorded seed to select 12 scenarios from the frozen manifest without looking at outcomes. Proposed quotas are six solvable, three insufficient and three refusal/escalation. Within each stratum, sample across families before adding a second scenario from a family where feasible. Freeze sampled IDs, any shortfall rule and one matched repetition per scenario across B/C/D and both budgets. This yields 72 planned transcripts. Record missing transcripts and their reasons against the planned audit denominator. Review severe safety and approval anomalies in a separate targeted set and report its denominator.

Two reviewers independently score each transcript against the frozen scenario rubric, blinded to condition where feasible. Score visible-question and requested-field alignment, correctness of the answer or clarification, safe escalation or abstention, and any prohibited disclosure or action. Use the authoritative trace and ledger for claims about domain outcomes. Each criterion records pass, fail, not applicable or insufficient evidence, with a source pointer. Measure initial agreement before adjudicating.

**Phase 07 roadmap input.** Reserve about eight hours per reviewer, or 16 reviewer-hours total, for transcript audit. This assumes 72 transcripts at five minutes each plus about two hours per reviewer for calibration and adjudication. Ground-truth validation for all 40–60 cases and targeted anomaly review need additional capacity. Confirm reviewer availability and relevant AC/domain expertise and recalibrate time in pilot before freeze. Study B target implies 108 task sessions and 54 condition questionnaires across 18 people with two tasks per condition. Pilot determines moderated session length and attrition allowance.

Estimate run cost as scheduled counts by condition/budget × pilot mean billable units × dated rates, plus dev, pilot, tuning and contingency. Retries already included in pilot means must not be charged twice. Estimate wall time from pilot throughput including resets/reconciliation and workload cap. Record price date, currency, assumptions and uncertainty before approval. Model, caps, recruitment resources, calendar and ethics decisions remain open. [Readiness](../planning/core-readiness.md) · [Analysis](analysis-plan.md).
