# HomeCare AI MVP scope

**Approved lifecycle rebaseline, 2026-12-05.** The earlier intake scope and its sample-size assumptions are superseded. Runtime action authority, identity and research gates remain open. [Impact audit](../discovery/lifecycle-scope-change-2026-12-05.md).

## Delivery boundary

| Environment | Required use and evidence |
| --- | --- |
| Sandbox | Development, unit tests and controlled failure simulation. Label all simulated outcomes and exclude them from primary study results. |
| HomeCare Research Environment | Mandatory milestone, currently blocked. Integrate Vietnamese multi-turn chat and approval into the existing Android customer app. All study conditions use the actual Gateway, Java APIs, services, business rules and database schema on isolated research data. Use the existing Manual flow even when AI is offline. Synthetic accounts, devices and offerings are appropriate. |
| Production | Deferred. Research access and research results confer no production release approval. |

**Must:** complete the directed paid-repair, quote-required [journey](user-journeys.md) through review and care history, with verified reads, autonomous tool selection, shared deterministic policies, distinct customer approvals and authoritative Java outcomes. Cover supported fixed-price, warranty and exception branches after the first complete vertical journey. Preserve Java authority and existing domain checks. **Deferred:** public web chat, RAG, multimodal input, production deployment and unsupported payment operations.

## Configurations and research

| Condition | Role |
| --- | --- |
| A — Manual | Existing non-LLM workflow, available independently. Mandatory participant comparison in Study B. |
| B — Single Agent | Strong single generalist selects tools directly across all six journeys. |
| C — Workflow Generalist | Orchestrator delegates dynamically to generalist workers using shared workflow and task objectives. |
| D — Multi-Agent Specialist | Same C workflow, worker structure and grants, differing only in specialized worker role instructions. Select the smallest justified roles after pilot traces across Device/Care, Diagnostic/Safety, Recommendation, Lifecycle and Commerce/Review. |

B/C/D share model/version/settings, business tools, fixtures, output contracts and deterministic policies. C/D share orchestrator, routing, delegation names, worker step objectives, schemas, tool scopes, context/history and retries. Only worker role instructions differ. Call tools or delegate according to the task. The UI renders results and captures approval. It does not choose the domain command.

**Study A is mandatory.** Compare B/C/D across simple reads, multi-tool tasks, customer mutations, multi-stage journeys, end-to-end service and exceptions on actual isolated HomeCare. Keep D−C as the controlled role-instruction contrast and Natural/Equal Budget methods where justified. An independent authenticated actor script supplies equivalent Organization and Technician transitions. Pilot scenario-family dependence, repetitions, budgets, reset throughput and cost before freezing any count; the former 40–60 cases and 720–1,080 trials are historical intake assumptions, not targets. Record the reset identifier before scoring each run.

**Study B is mandatory.** Participants perform equivalent household AC tasks using A (Manual), B (Single Agent) and D (Multi-Agent) in the same Android application against the same HomeCare backend. C serves the technical comparison in Study A. Proposed design: counterbalance task variants and condition order, restore equivalent data before each task, and collect consent before observation. Measure completion against the domain outcome or expected read/clarification, elapsed task time, interactions, errors, post-task usability and trust. Record participant count and missing observations. Limited recruitment calls for exploratory findings and explicit uncertainty.

## Research questions and evidence

1. **Technical effectiveness.** Under matched conditions, how does specialization change valid completion, clarification, abstention and errors? D−C isolates worker roles. B−C helps interpret the contribution of orchestration. Compare token usage, cost and latency alongside outcomes.
2. **Customer experience.** How do A, B and D differ in completion, time, interactions, errors, usability and trust on equivalent Android tasks? Interpret differences as comparisons of the complete customer experiences.

Correlate each anonymized run/task and condition with actual Gateway/API status, domain error or returned reference, subsequent authorized readback of persisted state, Android interaction events, tool calls and retries, latency, model/version, input/output tokens and priced cost. Record no model usage for Manual and measure its API and interaction path. Keep credentials and unnecessary personal data out of evidence. For writes, score success only when the returned request and persisted owner, provider, address, window and status agree. Record failed, unknown and reconciled outcomes distinctly. Export evidence before reset.

## Reconciliation and acceptance

The earlier research spec compares C0/C1/C2 and ends at a proposed draft. C0 maps to A, C1 broadly to B and C2 broadly to D. The revised protocol adds C, mandates A/B/D user evaluation and follows an approved request through actual Java persistence. This owner correction supersedes the v1.4 sandbox-first completion criterion and optional Study B. Retain the prior safeguards on personal scope, human choice, Manual fallback and quotation authority. Proposed update to older fixed clarification and timeout limits: calibrate shared limits during pilot and freeze before testing. [Research specification](../../../docs/research/ai-research-spec.md), [Decision Register including D-10](../../../docs/business/decision-register.md).

**Acceptance targets, unverified.** Exercise all six journeys and their applicable negative branches across B/C/D with real APIs. Verify the Manual baseline independently with AI offline. Require zero unauthorized mutations, duplicate requests, cross-owner disclosures, hazardous repair instructions or unsupported booking confirmations in acceptance cases. Validate unknown-outcome recovery against persisted Java state. Keep additional sandbox fault simulations separately labeled. Both studies require traceable outcomes and reproducible initial conditions.

**Design approved; runtime and research gates open.** Domain owners must verify each action's authorization and durable result; identity owners must settle issuance, refresh and replay retention. D-10/G1/G2 precede research writes. Research owners must settle participant recruitment, consent, task assignment and usability/trust instruments before Study B, and freeze shared budgets and timing limits before Study A. [Research readiness gates](../planning/core-readiness.md).
