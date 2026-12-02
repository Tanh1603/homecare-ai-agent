# HomeCare AI product vision

**Phase 01 draft for owner review.** The customer experience is Vietnamese. Appliance care is the product scope. Household air conditioners define the initial thesis evaluation scope.

## Customer and jobs to be done

The household-device manager is the person who looks after appliances, arranges service, and keeps track of past work and warranties. They may have bought the appliance elsewhere, have no device record, and describe symptoms in everyday language. Their recurring problems are finding the right record, understanding which action is safe next, and knowing whether a provider can serve their area and what they are agreeing to send.

| Job | Customer outcome |
| --- | --- |
| **JT1 — Find household records** | Identify the right appliance and understand its recorded service history and warranty status. |
| **JT2 — Decide what to do next** | Explain the symptoms in Vietnamese, supply missing details where useful, and get a safe next step or escalation. |
| **JT3 — Ask a suitable provider for service** | See provider and offering evidence, select an owned saved service address and a requested window, and approve one directed quote-required request. |
| **JT4 — Know what happened** | See the actual result of an approved request, recover safely after interruption, or use the existing Manual flow. |

The assistant chooses relevant tools and asks targeted questions across turns. The customer decides which provider to approach, which address and window to request, and whether to approve the request. Java retains authority over real domain data, access, eligibility, rules and transactions. Device registration and a purchase through HomeCare remain optional under the Service-First decisions. [HomeCare PRD](../../../docs/product/prd.md), [Service-First ADR](../../../docs/architecture/decisions/ADR-001-two-layer-service-and-device-separation.md), [Decision Register](../../../docs/business/decision-register.md).

## Product boundary

The thesis demonstrates the six [customer journeys](user-journeys.md) inside the existing Android customer app against the HomeCare Research Environment. It uses the actual Gateway, Java services, APIs, database schema and business rules with isolated, resettable research data. The first action sends one request to one selected provider. Its successful result is a request reference awaiting provider response. The requested window conveys a preference. Quotation issuance or acceptance, confirmed appointments and fulfillment belong to the existing Manual lifecycle.

Manual remains independently usable during AI outages. The sandbox supports development, unit tests and controlled failures. Production deployment is deferred. Both technical and participant studies require evidence from the integrated system.

Product acceptance concerns correct records, useful clarification, safe escalation, supported recommendations and truthful outcomes. Comparative performance, tokens, cost and latency are thesis measurements. Release and research gates are defined in [MVP scope](mvp-scope.md).
