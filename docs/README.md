# HomeCare AI Agent — Documentation Index

This index classifies repository documentation into **Active (V2)**, **Research & Evaluation**, and **Historical / Superseded** references so contributors and thesis reviewers can quickly distinguish current runtime truth from earlier design phases.

## Active Technical Documentation (V2)

| Document | Scope |
|---|---|
| [../README.md](../README.md) | Project overview, setup, configuration, runtime architecture, API summary, CI gates |
| [api/run-streaming.md](api/run-streaming.md) | REST, SSE (`Last-Event-ID`), Direct Verified Streaming, 9 UI blocks, Android contextual handoff, and Phase 08 Study Telemetry API |
| [architecture/system-design.md](architecture/system-design.md) | V2 system topology, AI PostgreSQL data ownership (`0001..0004`), failure isolation |
| [architecture/agent-design.md](architecture/agent-design.md) | Shared `B`/`C`/`D` Pydantic AI runtime, `ReplyPlan`, `presentation_intent`, grounded Vietnamese renderer |
| [architecture/tool-contracts.md](architecture/tool-contracts.md) | All 21 registered read-only tools, `ReferenceRegistry` opaque refs, and non-tool saved-address resolution |
| [engineering/conventions.md](engineering/conventions.md) | Coding, testing, and verification conventions |
| [testing/ai-assistant-demo-and-thesis-evidence.md](testing/ai-assistant-demo-and-thesis-evidence.md) | Demo runbook and thesis verification evidence |

## Research & Usability Study

| Document | Scope |
|---|---|
| [research/experiment-design.md](research/experiment-design.md) | Active header for `MANUAL` vs `AI_ASSISTED` (`multi_agent_1x3`) + archived legacy draft |
| [research/research-protocol.md](research/research-protocol.md) | Study procedures, controls, and ethics guidelines |
| [research/usability-study-runbook-vi.md](research/usability-study-runbook-vi.md) | Quy trình & bộ tài liệu thực nghiệm người dùng thật (Consent, đối trọng, Bộ A/B, SUS 10 câu, checklist) |
| [research/dataset-design.md](research/dataset-design.md) | Evaluation scenarios and fixture design |
| [research/evaluation-metrics.md](research/evaluation-metrics.md) | Effectiveness, efficiency, and satisfaction metrics (ISO 9241-11:2018) |
| [research/analysis-plan.md](research/analysis-plan.md) | Statistical analysis and transcript audit plan |

## Historical / Superseded Archives (Retained for Traceability)

These documents capture earlier design iterations, ADRs, discovery audits, and implementation plans. Do not treat them as current runtime contracts where they conflict with the Active V2 docs above.

| Path | Status | Notes |
|---|---|---|
| [architecture/action-execution.md](architecture/action-execution.md) | **Superseded / Deferred** | Deferred Java `ActionProposal` write-execution protocol; V2 uses read-only tools + native Android handoff |
| [architecture/agent-contracts.md](architecture/agent-contracts.md) | **Historical** | Early Phase 04/05 contract draft |
| [architecture/conversation-design.md](architecture/conversation-design.md) | **Historical** | Early conversation design; see `api/run-streaming.md` for V2 |
| [architecture/data-ownership.md](architecture/data-ownership.md) | **Historical** | Early data ownership draft; see `architecture/system-design.md` for current 4-table schema |
| [architecture/integration-contracts.md](architecture/integration-contracts.md) | **Historical** | Early integration contract draft |
| [architecture/decisions/architecture-directions.md](architecture/decisions/architecture-directions.md) | **Historical ADR** | Early architectural direction decisions |
| `discovery/*`, `planning/*`, `product/*`, `promt/*` | **Historical** | Phase 00–07 discovery audits, roadmaps, and prompt playbooks |
| `superpowers/plans/*`, `superpowers/specs/*` | **Historical** | Point-in-time implementation plans and design specs |
