# Phase 05 business tool contracts

**Approved lifecycle direction, 2026-12-05.** The six reads and request proposal below form the first vertical slice, not a registry cap. Java routes are relative to `/api/v1` and return `ApiResponse<T>`. Model-facing signatures remain proposed until typed contract and actor verification. [Lifecycle source matrix](../discovery/lifecycle-scope-change-2026-12-05.md) · [Readiness gate](../planning/core-readiness.md).

## Lifecycle registry expansion

Derive new typed reads from verified customer operations: device lifecycle, schedules, service/provider detail and coverage, request/quotation state, booking and work progress, payment summary, review eligibility/result and post-service care. A read must distinguish empty, denied, missing and unavailable evidence. Mutation candidates are request creation/cancellation, quotation decisions, supported booking and warranty operations, rescheduling, extra-cost and revised-quote decisions, completion acceptance/revision and review submission. Admit each only after its owning Java service supplies immutable terms, personal approval, execution-time authorization, durable outcome and reconciliation. The primary agent alone proposes/resumes; workers stay read-only. Organization, Technician and payment-ledger writes are excluded from customer AI grants. B/C/D use one shared registry and policy. See [action execution](action-execution.md).

## Common read contract

`Ref<T>` is an opaque runtime-issued reference to a typed resource, actor/session and evidence source. The adapter resolves it to the Java UUID and verifies its type and permitted scope. The caller cannot supply actor, credential, base URL, condition, admin flags or organization header. All Household calls use verified personal delegation. Public active Provider reads run under the same allowlisted adapter. Domain validation remains authoritative.

`PageIn(page:int=1,size:int=20)` accepts page ≥1 and size 1–100. `Page<T>` carries items and Java page, size, totalItems and totalPages. Missing optional fields remain null. Nonpaged contracts reject paging arguments. `Read<T>` carries a correlation reference and one of OK(T), EMPTY(collection with pagination where present), NEED_INPUT(field), INVALID(field), INACCESSIBLE, UNAVAILABLE. A missing required selection prompts clarification. Malformed arguments fail before HTTP. Unknown or inaccessible resource returns INACCESSIBLE without revealing existence. Keep actual denied versus missing status in restricted audit telemetry. Unauthorized sessions require reauthentication. A successful empty page is distinct from unavailable evidence. Respect page boundaries before drawing conclusions about an entire list. Source: `libs/common-web/.../PageResponse.java:7–36`.

All six reads use validated typed inputs, a per-hop timeout and overall task deadline. Retry transient transport errors, throttling or temporary upstream failures only within the shared bounded retry/time budget and any Retry-After limit. Denials, missing records and invalid requests receive no automatic retry. On timeout exhaustion, malformed upstream data or incomplete evidence return UNAVAILABLE. Omit contact details, raw evidence documents, private notes, serials and unrelated IDs. Bound and sanitize display text and treat it as untrusted. Trace raw attempted operation and redacted attempted arguments, policy allow/deny and reason, validated arguments, downstream result code, retries, latency and correlation ID. Preserve pre-validation attempts without storing secrets or unnecessary PII.

## Read mappings and acceptance cases

| Tool and purpose | Proposed input → safe output | Verified owner and mapping | Required positive and negative checks |
| --- | --- | --- | --- |
| `get_my_devices` — choose an owned appliance | `(household?:Ref<Household>, status?:ACTIVE/ARCHIVED/ALL, PageIn) → Read<Page<DeviceSummary>>`. Summary = device ref, name, type, status. | Household GET `/devices`, optional householdId/status/page/size. `HouseholdController.java:157`, `PageResponse<DeviceResponse>`. | Verify two pages for one owner, valid empty page and invalid status/size. A foreign household cannot expand scope. |
| `get_device_details` — identify an appliance | `(device:Ref<Device>) → Read<DeviceDetail>`. Summary plus brand/model when available. | Household GET `/devices/{deviceId}`, `DeviceResponse` and ETag. `HouseholdController.java:172`, `HouseholdDtos.java:98`. Keep version/ETag in runtime evidence. | Verify known owned detail, stale/foreign reference and unknown device. Confirm serial and owner ID are absent. |
| `get_care_history` — retrieve recorded work | `(device:Ref<Device>, PageIn) → Read<Page<Care>>`. Care = kind, sanitized title, occurredAt if present. | Household GET `/devices/{deviceId}/care-history`, `PageResponse<CareRecordResponse>`. `HouseholdController.java:415`, `HouseholdDtos.java:361`. | Verify dates and empty owned history. Denied parent or service outage cannot appear as empty history. |
| `check_warranty` — summarize records | `(device:Ref<Device>, PageIn) → Read<Page<Warranty>>`. Warranty = category, issuer, recorded status, verification/validity status, start/end dates when present. | Household GET `/devices/{deviceId}/warranties`, `PageResponse<WarrantyResponse>`. `HouseholdController.java:260`, `HouseholdDtos.java:180`. No claim RPC exposure. | Test expired, unverified, multiple and missing records. No record leaves coverage unknown. Reject foreign device and assertions of claim acceptance. |
| `search_services` — browse active catalog | `(category?:string, query?:string, provider?:Ref<Provider>, PageIn) → Read<Page<Offering>>`. Offering = paired offering/provider refs and names, category, price type, published price/inspection fee and policy if applicable. | Provider GET `/services`, category/q/providerId/page/size. Force includeInactive=false. `ProviderPublicAndTechController.java:53`, `ProviderDtos.java:83`, `ServiceOfferingResponse`. | Verify active-only results, return an empty page for no matches, reject inactive-scope injection. A quote-required base price cannot become a final quotation. |
| `find_eligible_providers` — choose a covered offering | `(category:string, area:Ref<ConfirmedArea>) → Read<List<Offering>>`. Each pair retains its eligibility-query provenance. Requested slot is outside this predicate. | Provider GET `/services/eligible` with category, provinceCode and/or wardCode from the validated area. Nonpaged list of `ServiceOfferingResponse`. `ProviderDomainService.java:439–515` applies coverage/qualification and ranking. | Require a nonblank category and resolvable area. Verify out-of-area/unqualified exclusion, multiple offerings for one provider, and zero candidates. Omitted location must never silently bypass coverage. An oversized result must be explicitly bounded/marked incomplete or fail closed. Never assert schedule availability. |

## Address selection and parity

**Proposed wire types for the projected records.** A question mark denotes a nullable value. UUIDs from Java become typed refs before entering model context. Preserve Java date/instant precision and report missing values without guessing.

```text
DeviceSummary(ref:Ref<Device>, name:string, type:string?, status:string?)
DeviceDetail(summary:DeviceSummary, brand:string?, model:string?)
Care(kind:string?, title:string?, occurredAt:Instant?)
Warranty(category:string?, issuer:string?, status:string?, verification:string?,
         validity:string?, startsOn:LocalDate?, endsOn:LocalDate?)
Offering(ref:Ref<Offering>, provider:Ref<Provider>, providerName:string?, name:string,
         category:string, priceType:string, fixedPriceVnd:int64?, inspectionFeeVnd:int64?,
         inspectionFeePolicy:string?, inspectionFeeWarning:string?)
```

Map fixedPriceVnd from published basePrice only for a fixed-price offering. Preserve absent fee versus an explicit zero. The eligibility result carries the shared query correlation reference; selecting an offering preserves the pair and its provenance.

**Verified** `AddressBookController.java:47,80,91` resolves personal owner and provides list/detail at GET `/addresses` and `/addresses/{addressId}`. Use the existing Android picker or the equivalent scripted customer selection. Resolve the selected ID under the owner and issue the conversation selection/area reference. Pass minimal area evidence to the model and the owned address reference to proposal registration. Missing/inactive/foreign addresses require reselection or Manual address management. Full canonical address is customer-visible through Java. No additional model tool is required.

All three AI modes use the same adapter registry, domain schemas, output projection and policy. C/D share worker tool grants and differ only in worker role instructions. Device workers have the first four reads, diagnostic workers use supplied context, and recommendation workers have the two Provider reads. Only the primary agent can select the single mutation tool. Customer selection expresses intent. [Action contract](action-execution.md) · [Agent design](agent-design.md).
