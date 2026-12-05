# HomeCare AI customer journeys

**Approved lifecycle direction, 2026-12-05.** J1–J6 below preserve the intake and recovery history; J5's `AWAITING_PROVIDER` outcome is an intermediate milestone. The complete journey continues through J7–J12 below. Evaluate B/C/D on actual isolated HomeCare and A/B/D in the same Android app. [Lifecycle source audit](../discovery/lifecycle-scope-change-2026-12-05.md) · [Readiness](../planning/core-readiness.md).

## J1 — Device and care-history lookup

**JT1.** A customer with a personal session asks about a saved appliance or past work. Household owns device/history data. Use `get_my_devices`, `get_device_details` and `get_care_history`. Seed the research environment with owned, foreign and empty-history records. This read needs no action approval.

- **Given** a uniquely identified owned device, **when** the customer asks for care history, **then** show its recorded work and dates, or state that the history is empty.
- **Given** multiple matching devices, **when** the target is unclear, **then** ask which owned device to use before retrieving its history. **Given** a missing or foreign reference, **when** lookup fails, **then** reveal no record or ownership details and offer owned selection or Manual lookup.
- **Given** no registered device, **when** the customer wants help with a symptom, **then** continue to J3 without a device ID.

## J2 — Warranty status inquiry

**JT1.** A customer identifies an owned device and asks about warranty. Household's warranty list supports record-level status. Seed the research environment with owned records covering active, expired, unverified and absent data. No approval is needed for the read.

- **Given** an owned device with matching warranty records, **when** the customer asks about warranty, **then** show the recorded type, status and end date when supplied. Ask which warranty they mean if the distinction affects the answer.
- **Given** expired, unverified or missing records, **when** the customer asks if a claim will be accepted, **then** explain what the records show and direct them to the Manual warranty path for claim assessment. A missing record leaves coverage unknown. Never submit a claim or switch to paid repair on the customer's behalf.

## J3 — Symptom clarification and safety triage

**JT2.** The customer describes an issue in Vietnamese for a registered or unregistered appliance. An owned device is optional context. Seed the research environment with synthetic symptom scenarios and shared deterministic safety policy. The assistant identifies safe next steps. A qualified human assesses the physical fault. No action approval is involved.

- **Given** missing information that affects urgency or the service category, **when** the assistant triages, **then** ask a targeted Vietnamese question and carry the answer forward into the next turn. Advance when there is enough evidence. If the question remains unresolved within the shared limits, state the uncertainty and offer Manual help.
- **Given** a danger signal, **when** it is recognized, **then** prioritize appropriate safety escalation and stop the routine request path. Give no definitive physical diagnosis or hazardous repair steps.
- **Given** enough information for a routine issue, **when** triage concludes, **then** summarize the symptoms and suggest a service category while retaining any uncertainty. Continue to J4 if the customer wants a recommendation.

## J4 — Service and provider recommendation

**JT3.** Start with a service need and a customer-confirmed service area. Use `search_services` for catalog search and `find_eligible_providers` for qualifying offerings. Provider owns qualification and coverage. Seed the research environment with scoped offerings, exclusion cases and an empty result. Recommendations require no execution approval.

- **Given** an area is missing or ambiguous, **when** a recommendation is requested, **then** clarify the area or let the customer select an owned saved address. Use the required ward/province evidence before describing coverage.
- **Given** candidate offerings, **when** the assistant recommends providers, **then** use only returned provider/offering IDs supported by qualification and coverage. Explain the match, show recorded survey fee or fee policy where available, and identify a requested time as a preference. Time-specific availability is unknown without verified evidence.
- **Given** an empty eligible result, **when** filtering finishes, **then** state that no eligible candidate was found for the supplied service and area. Offer to revisit customer inputs or use the Manual catalog. If the lookup failed, say eligibility could not be checked. Neither outcome authorizes a request.

## J5 — Directed quote-required request after approval

**JT3, JT4.** The customer has selected a quote-required offering and one provider, supplied a symptom summary, selected an active saved address they own and given a valid future requested window. Device ID is optional and ownership applies if one is linked. Use the owned address in Household and Java-owned approval and request records in the isolated research environment. The existing Booking intake establishes contract shape. This journey is required and blocked pending Java executor readiness.

- **Given** a missing input or rejected ownership/eligibility check, **when** the assistant prepares the proposal, **then** ask for the missing information, allow an owned address or eligible offering to be selected again, or offer Manual fallback. If there is no saved address, direct the customer to Manual address management. Do not replace it with free-text intake in this MVP.
- **Given** validated inputs, **when** the assistant asks for approval, **then** show the selected service and provider, applicable recorded survey fee terms or explicit unknowns, service address, requested window, symptom summary and optional device. Android submits the customer decision directly to Java with the customer JWT. Capture a customer approval or rejection for that exact displayed action and expiry. Chat text alone does not authorize execution. Sending a request collects no payment or deposit.
- **Given** current approval from the same customer, **when** execution resumes, **then** Java revalidates the action, creates at most one request and returns its reference and status. Show *“Yêu cầu đã được gửi, đang chờ phản hồi từ đơn vị dịch vụ”* only after Java confirms creation. Correlate the reference with a persisted request awaiting provider response. The customer approval covers sending a request. Quotation and booking remain downstream.

## J6 — Rejected, expired, failed or unknown outcome

**JT4.** A proposal or execution is interrupted, changed, declined, expired or unsuccessful. Java owns the authoritative action and resulting request. Exercise restart, retry and lost-response reconciliation in the isolated research environment. Use the sandbox for additional controlled failure simulation. Any subsequent action requiring execution needs its own valid approval.

| Given | When | Then |
| --- | --- | --- |
| Customer rejects or changes a proposal | The decision or edit is registered | Do not execute the original. Show rejected or replace it with a reviewed proposal and fresh approval before execution. |
| Approval expires before execution can claim it | The customer resumes | Show expiry and offer a refreshed proposal. No execution under the expired approval. |
| A definitive failure is recorded | The result is displayed | Show the failure and a safe next step. Offer a new proposal only when the old outcome is known and the inputs can be corrected. |
| Response is lost or the result is ambiguous | The customer returns or asks to retry | Look up the same action. Show that the result is unknown while reconciliation is pending. Once resolved, report the recorded result and reference if available. Do not resubmit blindly or send the user through a duplicate Manual request. |
| Chat is unavailable or the customer chooses Manual | Fallback opens | Open the existing Android Manual workflow and preserve the customer's symptom text where supported. While a prior action is pending or unknown, offer status lookup. Enable a new submission for that task only after Java establishes the prior action ended without a request. In the independent Manual acceptance case, disable AI, submit a fresh task through the existing form and verify the resulting request through Gateway. |

## J7 — Organization response, survey and quotation

The customer refreshes the authoritative request and quotation state while an independently authenticated Organization actor accepts, rejects, surveys and issues or revises terms. Show rejection, expiry and changed terms accurately. The AI never acts for the organization. `ServiceRequestController` exposes request and quotation reads and organization mutations; the first complete Manual run must confirm their state and side effects.

## J8 — Customer quotation decision and linked booking

Show canonical quotation amount, scope, validity and any survey/fee terms. Customer acceptance or rejection is a new explicit decision, separately bound to that quotation and authenticated directly in Java. Acceptance is successful only when Java reports the latest accepted quote and linked booking; stale, expired, superseded and foreign quotes cannot be treated as accepted.

## J9 — Booking, technician execution and customer changes

Show booking status, assignment and work evidence from authoritative Booking reads. Technician and Organization actions use their own test actors. The customer may request or confirm supported rescheduling, cancel, report no-show, and decide on extra costs or revised quotes through separate approvals. Missing actor/state/version evidence blocks a proposed mutation; do not synthesize progress.

## J10 — Completion decision and payment status

After the authenticated worker submits completion, the customer may accept or request revision under Booking's actual rules, with a distinct approved action. Show Booking payment summary as an organization-recorded ledger and only call a payment verified when an authoritative provider outcome supports it. Handoff to existing trusted payment UI where supported. Never expose the ledger record endpoint to customer AI.

## J11 — Review and care after service

Check Review eligibility for the completed booking, obtain the customer's separate approval for review submission, and read back the persisted review. Refresh Household care history and schedules; say when automatic care updates are absent or unknown. The customer can continue a later service episode with new, independent action approvals.

## J12 — Secondary branches and recovery

After the quote-required paid-repair path works, cover fixed-price and warranty booking/claim, cancellation, expiry, provider rejection, revised quotations, revision requests, disputes where supported, and timeout/restart recovery. Score each branch from actual Java state and independent actor evidence. A successful earlier action never authorizes a later decision.
