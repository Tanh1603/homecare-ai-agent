# HomeCare AI product vision

**Approved lifecycle scope, 2026-12-05.** The customer experience is Vietnamese. Appliance care is the product scope. Household air conditioners define the initial thesis evaluation scope. The prior request-intake-only boundary is superseded; see the [source-backed lifecycle audit](../discovery/lifecycle-scope-change-2026-12-05.md).

## Customer and jobs to be done

The household-device manager is the person who looks after appliances, arranges service, and keeps track of past work and warranties. They may have bought the appliance elsewhere, have no device record, and describe symptoms in everyday language. Their recurring problems are finding the right record, understanding which action is safe next, and knowing whether a provider can serve their area and what they are agreeing to send.

| Job | Customer outcome |
| --- | --- |
| **JT1 — Find household records** | Identify the right appliance and understand its recorded service history and warranty status. |
| **JT2 — Decide what to do next** | Explain the symptoms in Vietnamese, supply missing details where useful, and get a safe next step or escalation. |
| **JT3 — Ask a suitable provider for service** | See provider and offering evidence, select an owned saved service address and a requested window, and approve one directed quote-required request. |
| **JT4 — Complete and track service** | Follow organization response, survey, quotation, booking, technician work and completion; make each material customer decision explicitly. |
| **JT5 — Settle and care afterward** | See authoritative payment status, use an authorized payment handoff, review the service and inspect updated care history. |

The assistant chooses relevant tools and asks targeted questions across turns. The customer decides which provider to approach, which address and window to request, and whether to approve the request. Java retains authority over real domain data, access, eligibility, rules and transactions. Device registration and a purchase through HomeCare remain optional under the Service-First decisions. [HomeCare PRD](../../../docs/product/prd.md), [Service-First ADR](../../../docs/architecture/decisions/ADR-001-two-layer-service-and-device-separation.md), [Decision Register](../../../docs/business/decision-register.md).

## Product boundary

The thesis demonstrates the complete [customer journey](user-journeys.md) inside the existing Android customer app against the HomeCare Research Environment. It uses the actual Gateway, Java services, APIs, database schema and business rules with isolated, resettable research data. Prioritize the directed PAID_REPAIR + QUOTE_REQUIRED path through quotation, booking, execution, completion, payment status, review and care history. A request awaiting provider response is an intermediate milestone. Fixed-price, warranty and supported exception branches follow with their own evidence. Java services and authenticated external actors retain domain authority.

Manual remains independently usable during AI outages. The sandbox supports development, unit tests and controlled failures. Production deployment is deferred. Both technical and participant studies require evidence from the integrated system.

Product acceptance concerns correct records, useful clarification, safe escalation, supported recommendations and truthful outcomes. Comparative performance, tokens, cost and latency are thesis measurements. Release and research gates are defined in [MVP scope](mvp-scope.md).
