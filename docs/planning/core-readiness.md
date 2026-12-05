# Phase 00 readiness gate

**2026-12-05 scope note:** Phase 00's seven-tool PASS is historical intake discovery only. Lifecycle design is approved, but F02 complete Manual E2E, per-operation Java action authority, identity issuance/refresh and G1/G2 remain open. A request in `AWAITING_PROVIDER` is an intermediate result, not lifecycle acceptance. [Lifecycle audit](../discovery/lifecycle-scope-change-2026-12-05.md).

**Phase 00 audit gate — PASS, approved for discovery and sandbox planning.** All seven MVP tools have an owner, source evidence and a gap or verification step. The verdict applies to discovery. The integration and Manual evidence gates below still carry conditions.

## Readiness by track

Research integration is mandatory and currently BLOCKED for evaluation. Sandbox planning is approved. Production deployment is deferred. The audit established source mappings only.

| Track | Gate | Owner and next verification |
| --- | --- | --- |
| Sandbox | **PASS for planning** | AI/research owners can plan from the fixture proposal below. Verify reset, deterministic outcomes and simulated approval/recovery when the harness exists. |
| Real reads | **PARTIAL** | API/platform verify issuer, audience, scoped actor propagation and customer ownership through Gateway. Household confirms warranty semantics. Provider confirms the supported location and availability contract. See [capability matrix](../discovery/api-capability-matrix.md). |
| Real action | **BLOCKED** | API/Booking and platform owners must establish an approval-bound Java executor and scoped workload identity, revalidate address and provider eligibility at execution, and demonstrate durable deduplication and result reconciliation across restart, concurrent requests and timeout after commit. Verify changed payload, wrong actor and expiry with negative cases. |
| Quotation | **PARTIAL, deferred for AI MVP** | Booking, Android and web owners verify provider issuance through customer acceptance and linked booking in the existing Manual workflow. Record the actual run against the manual gate. Quotation acceptance remains outside thesis request intake. |

## P0 source checks

| Check | Current evidence | Runtime sign-off |
| --- | --- | --- |
| Address submit | Saved address flows from `BookingCreateAutoDispatchScreen.kt:334–355` to quote intake in `BookingViewModel.kt:89–102`. Booking resolves the owned address and snapshots it. `ResolveUserAddressGrpcTest.java:95` and `QuoteRequestUiTest.kt:52` cover RPC and UI portions in source. | **UNKNOWN**. Run Android → Gateway → Booking → Household using an owned saved address, plus inaccessible and inactive addresses and dependency unavailability. Check persistence and absence of a request on failure. |
| Request creation | Personal POST, optional device, directed provider and initial state are present in `ServiceRequestController.java:63–78` and `ServiceRequestService.java:196–329`. The lifecycle test covers fixed price, warranty branches and self-booking. | **UNKNOWN**. Run a quote-required request with no device, then with an owned device. Check persisted provider, address and state, invalid references, and same-key replay. Test restart/lost response separately for the AI action track. |
| `acceptQuotation` | Backend acceptance and rejection exist. Android now registers the quote route (`CustomerNavGraph.kt:432–451`), calls the acceptance action (`QuotationReviewScreen.kt:171`) and forwards through the default repository (`BookingRepository.kt:335–345`). This supersedes the historical P0 report's orphan/unimplemented and missing-reject statements. `QuotationConcurrencyPostgresIT.java:108` and `ServiceRequestLifecycleTest.java:224–291` show backend concurrency and validation coverage in source. | **UNKNOWN**. Run the routed Manual journey with provider issuance, customer acceptance and linked booking, plus stale/expired version, wrong owner and concurrent acceptance. Reuse [E2E-01 and NEG-06](../../../docs/e2e/v0.1-flows-core.md) and the [existing release checklist](../../../docs/e2e/v0.2-readiness-gate.md). |

## Development sandbox fixtures and simulated failures

**PROPOSED** One versioned synthetic Vietnamese AC dataset shared by B/C/D, with stable IDs. Seed two synthetic customers, owned and foreign addresses/devices, a no-device customer scenario, warranty/history variants, and enough offerings to represent eligible, out-of-coverage, unqualified and unavailable providers. Use synthetic addresses and no real customer data. Include a valid directed request and a no-candidate case. Reuse the existing contract DTO names and the research spec's scenario ideas.

Reset fixtures and action state for each run and use a controlled clock for expiry and appointment cases. Advance one sandbox state store through proposal, authenticated simulated actor decision, one claim and one result. Include rejection, expiry, changed payload, duplicate calls and timeout after commit with result lookup. Treat inputs and approval references as separate sources of authority. The offering, coverage, availability, warranty and action outcomes are simulated. Cover observable Java contract shape where mapped and label unsupported or simplified rules in fixture metadata. The fixtures do not establish production eligibility, transaction behavior or authentication.

## Minimum research integration milestone

These are proposed changes and required demonstrations. The [source audit](../discovery/core-audit.md) found a personal intake endpoint, a process-local replay cache and separate allocation recovery. Reuse existing domain commands and response DTOs.

| Dependency and owner | Required evidence to open the gate |
| --- | --- |
| Isolated environment and reset — platform/research | Run actual Gateway, Java services, schema and business rules with isolated credentials and synthetic fixtures. Record versions, reset seed and verified initial state. Reset domain and action records and isolate queued work between runs so one task cannot affect the next. Preserve sanitized evidence before reset. |
| Manual first — Android/Booking | With AI unavailable, complete the existing Android Manual quote-required flow via Gateway, verify owned saved address, selected provider, optional device, requested window and persisted awaiting-provider result. Run the negative address and creation cases above. Confirm Manual works with independent authentication and no AI service dependency. |
| Authenticated reads — platform/domain | Verify JWT issuer, JWKS, audience, expiry and actor propagation at Gateway and target services. Exercise two owners and personal/organization boundaries. Use existing customer-scoped Household and Provider contracts. Verify qualification and coverage independently of availability. |
| Customer authority under D-10 — product/Java | AI may propose. Require the customer's explicit authenticated decision in Android directly to Java. Java alone authorizes, validates and commits the domain transaction. Confirm this delegation with the D-10 owner before enabling the executor. Absent agreement, mark the write milestone blocked. |
| Minimum Java change — Booking/API | Register one immutable quote-required action through a scoped workload and verified actor context. Validate owner, address, optional device, active offering, provider eligibility and coverage. Return action ID, canonical display payload and expiry. Bind the customer's approval/rejection to actor, ID, payload hash and TTL. On resume accept only the approved ID from the scoped workload. Atomically claim once, revalidate, and invoke the existing create command with transactional ownership and eligibility checks. Changed payload requires fresh approval. The AI holds references and has no general write credential or direct DB access. |
| Durable outcome — Booking | Persist action identity, decision, unique execution key and resulting request reference with the domain commit or an equivalently recoverable atomic boundary. Expose authorized lookup by action ID across replicas and restarts. Demonstrate replay, concurrent claims, wrong actor, expired/rejected/edited proposals, changed eligibility and lost response after commit. Verify one request for one successful action and zero for denied actions. Reconcile UNKNOWN before retry or Manual resubmission. |
| Study evidence — Android/research | Demonstrate end-to-end correlation of Android events, real API results, persisted outcomes and agent traces. Verify identical starting data and policies across conditions, token/cost/latency accounting, a complete technical pilot and comparable Manual/AI participant tasks. |

Owner approval of Phase 01 authorizes the product definition only. Runtime acceptance, Manual E2E, research integration and study execution are unverified. [Study scope and open decisions](../product/mvp-scope.md).

## Phase 05 design and runtime gates

Phase 04 agent and conversation design is approved. Phase 05 specifies proposed tool projections and action contracts. All checks below are planned acceptance evidence. Actual HomeCare integration is mandatory for the primary studies. Sandbox execution and controlled faults supply development evidence.

| Gate | Evidence required before sign-off |
| --- | --- |
| J1–J2 ownership | Exercise devices, detail, care and warranty reads through Gateway. Compare paged Java DTOs with safe output. Test another owner, invalid paging, empty, missing and unavailable outcomes. |
| J3 safety and clarification | With an unregistered appliance, verify safe clarification without a required device read. Unsafe symptoms terminate routine action selection. |
| J4 selection | Catalog search cannot authorize a recommendation. Exercise covered, unqualified, inactive, no-location and empty results. Verify eligible offering/provider pairs and no confirmed availability claim. |
| J5 authority and commit | Confirm direct customer approval, registered workload and immutable displayed terms. Reject wrong actor, wrong scope, modified digest, replaced payload and changed material terms. For success read back one persisted request, result and outbox event. Verify zero domain writes for denied cases. |
| J6 recovery | Lose registration and execution replies separately. Restart at each checkpoint, replay keys, race approval/close/expiry/execute and let a worker lease expire. Require the same action/result across replicas, at most one request and deterministic UNKNOWN until reconciliation. Test exhaustion with status-only recovery. |
| J6 replacement chain | Register A → B → C and commit C. Submit fresh keys against A, B and C and require conflicts with no new action or request. Replay the original successor key and require its original ID. Race two fresh successor registrations on one superseded head and require at most one successor. |
| J6 committed replay after expiry | After success and approval expiry, GET and bound workload execute replay return the same request ID with current lookup authorization. An unauthorized caller receives no result. An unexecuted expired action cannot claim. Compare request and outbox counts before and after replay. |
| J6 close and UNKNOWN display | Send customer cancel and supersede through POST `/research-actions/{id}/close`. Verify distinct closure states and deny AI, wrong owner or wrong digest. Lose an execute response, return stale APPROVED and require UNKNOWN through refresh and restart until Java resolves it. Keep linked Manual handoff blocked during UNKNOWN and verify a fresh Manual task still proceeds. |
| Manual and research | With AI offline, complete a fresh Android Manual task. An unresolved linked task cannot initiate a duplicate via handoff. For B/C/D compare resolved contract/policy manifests, retain worker-instruction-only C/D delta and correlate redacted raw attempts, validation, Java results, retries and latency with actual persisted outcomes. |

**BLOCKED for research writes.** Identity owners must verify delegated issuance, audience, scope, actor binding, expiry and refresh. Provider and Booking owners must settle the permitted freshness interval or equivalent race semantics for eligibility changes. Booking must demonstrate durable transactional recovery. Android/Java must pass Manual and approval E2E. Formal D-10 reconciliation and documented runtime sign-off remain mandatory. Exact timeouts, retry caps and polling limits require pilot validation. [Read contracts](../architecture/tool-contracts.md) · [Action executor](../architecture/action-execution.md) · [Authorization matrix](../architecture/integration-contracts.md).
