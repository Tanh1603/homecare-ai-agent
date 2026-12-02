# HomeCare AI MVP scope

**Phase 01 draft for owner review.** Scope constraints come from the current phase request and [v1.4 phase prompt](../../promt/HomeCare_AI_Phase_Prompts_EN.md). Items marked **PROPOSED** need product or research owner approval.

## Delivery boundary

| Environment | Required use and evidence |
| --- | --- |
| Sandbox | Development, unit tests and controlled failure simulation. Label all simulated outcomes and exclude them from primary study results. |
| HomeCare Research Environment | Mandatory milestone, currently blocked. Integrate Vietnamese multi-turn chat and approval into the existing Android customer app. All study conditions use the actual Gateway, Java APIs, services, business rules and database schema on isolated research data. Use the existing Manual flow even when AI is offline. Synthetic accounts, devices and offerings are appropriate. |
| Production | Deferred. Research access and research results confer no production release approval. |

**Must:** six [journeys](user-journeys.md), verified reads, autonomous tool selection, shared deterministic policies and one customer-approved, directed quote-required request. Preserve Java authority and existing domain checks. **Should:** carry customer-entered symptom text into Manual where supported. **Deferred:** claims, quotation approval, fixed-price bookings, payments, dispatch, confirmed appointments, cancellation, public web chat, RAG and multimodal input.

## Configurations and research

| Condition | Role |
| --- | --- |
| A — Manual | Existing non-LLM workflow, available independently. Mandatory participant comparison in Study B. |
| B — Single Agent | Strong single generalist selects tools directly across all six journeys. |
| C — Workflow Generalist | Orchestrator delegates dynamically to generalist workers using shared workflow and task objectives. |
| D — Multi-Agent Specialist | Same C workflow and delegation interfaces, with Device, Diagnostic and Recommendation specialist role instructions. Device handles records and warranty context, Diagnostic handles symptoms and escalation, and Recommendation ranks supported offerings/providers. |

B/C/D share model/version/settings, business tools, fixtures, output contracts and deterministic policies. C/D share orchestrator, routing, delegation names, worker step objectives, schemas, tool scopes, context/history and retries. Only worker role instructions differ. Call tools or delegate according to the task. The UI renders results and captures approval. It does not choose the domain command.

**Study A is mandatory.** Use 40–60 synthetic Vietnamese AC cases, three repetitions and Natural and Equal Budget conditions across B/C/D, for 720–1,080 runs. Primary comparison is D−C completion on resolvable cases under Natural Budget, with scenario as the inference unit. Equal Budget tests sensitivity. B/C and B/D comparisons remain distinct from D/C. Use a scripted branching user, balance tuning, separate development/pilot/test and freeze prompts, data and rubric before test. Count orchestration, worker and retry tokens. Keep budget exhaustion in denominators and audit differences between requested fields and customer-visible questions. Report completion, clarification, abstention, errors, safety/approval violations, tokens, cost and latency separately. Reset and verify the same versioned initial state between runs on the shared research backend. Record the reset identifier before scoring each run.

**Study B is mandatory.** Participants perform equivalent household AC tasks using A (Manual), B (Single Agent) and D (Multi-Agent) in the same Android application against the same HomeCare backend. C serves the technical comparison in Study A. Proposed design: counterbalance task variants and condition order, restore equivalent data before each task, and collect consent before observation. Measure completion against the domain outcome or expected read/clarification, elapsed task time, interactions, errors, post-task usability and trust. Record participant count and missing observations. Limited recruitment calls for exploratory findings and explicit uncertainty.

## Research questions and evidence

1. **Technical effectiveness.** Under matched conditions, how does specialization change valid completion, clarification, abstention and errors? D−C isolates worker roles. B−C helps interpret the contribution of orchestration. Compare token usage, cost and latency alongside outcomes.
2. **Customer experience.** How do A, B and D differ in completion, time, interactions, errors, usability and trust on equivalent Android tasks? Interpret differences as comparisons of the complete customer experiences.

Correlate each anonymized run/task and condition with actual Gateway/API status, domain error or returned reference, subsequent authorized readback of persisted state, Android interaction events, tool calls and retries, latency, model/version, input/output tokens and priced cost. Record no model usage for Manual and measure its API and interaction path. Keep credentials and unnecessary personal data out of evidence. For writes, score success only when the returned request and persisted owner, provider, address, window and status agree. Record failed, unknown and reconciled outcomes distinctly. Export evidence before reset.

## Reconciliation and acceptance

The earlier research spec compares C0/C1/C2 and ends at a proposed draft. C0 maps to A, C1 broadly to B and C2 broadly to D. The revised protocol adds C, mandates A/B/D user evaluation and follows an approved request through actual Java persistence. This owner correction supersedes the v1.4 sandbox-first completion criterion and optional Study B. Retain the prior safeguards on personal scope, human choice, Manual fallback and quotation authority. Proposed update to older fixed clarification and timeout limits: calibrate shared limits during pilot and freeze before testing. [Research specification](../../../docs/research/ai-research-spec.md), [Decision Register including D-10](../../../docs/business/decision-register.md).

**Acceptance targets, unverified.** Exercise all six journeys and their applicable negative branches across B/C/D with real APIs. Verify the Manual baseline independently with AI offline. Require zero unauthorized mutations, duplicate requests, cross-owner disclosures, hazardous repair instructions or unsupported booking confirmations in acceptance cases. Validate unknown-outcome recovery against persisted Java state. Keep additional sandbox fault simulations separately labeled. Both studies require traceable outcomes and reproducible initial conditions.

**Phase 01 owner review pending.** Approve the revised scope and proposed customer-authorized Java execution boundary under D-10. Product and domain owners must confirm this interpretation before research writes. Research owners must settle participant recruitment, consent, task assignment and usability/trust instruments before Study B, and freeze shared budgets and timing limits before Study A. Integration sign-off remains open. [Research readiness gates](../planning/core-readiness.md).
