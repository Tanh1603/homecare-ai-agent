# Tasks – F02 Isolated HomeCare Research Environment

- [ ] T001 Record the owner-authorized test target, provisioning owner, Android access path, external effect isolation and approved test-account issuance. Confirm checklist entries against actual evidence. [FR-001, FR-004]
- [ ] T002 Provision or validate the named stack following T001. Run the rendered Compose JSON through `scripts/verify_f02_isolation.py`, then record image refs, schema, isolated volume/network/queue boundaries and effective host bindings. Never start the shared Compose configuration unchanged. [FR-001, FR-004]
- [ ] T003 Seed the approved synthetic data and capture the initial digest/readbacks. Keep reset authority and evidence export outside the app/runtime. Depends on T002. [FR-002]
- [ ] T004 Run S9 after T003. Restore twice, verify both readbacks, and check side effects and evidence isolation. [FR-001, FR-002, SC-001, SC-003]
- [ ] T005 In the authorized Android client with AI offline, verify Manual quote-required submission, device optionality, foreign address denial and persisted state. Depends on T002 and T003. [FR-003, SC-002]
- [ ] T005a Continue that same request through independently authenticated Organization and Technician acceptance, survey, quotation, linked booking, execution and completion. Record each Java state and actor. Depends on T005. [FR-003, SC-002]
- [ ] T005b Verify the customer quotation, applicable additional-cost and completion decisions, supported isolated payment status, review and care-history readback in Android and Java. Record gaps instead of simulating domain success. Depends on T005a. [FR-003, SC-002]
- [ ] T005c Exercise supported rejection, cancellation, expiry and lost-response branches with reset between cases and no duplicate writes. Depends on T004 and T005. [FR-002, FR-003, SC-001–SC-003]
- [ ] T006 Review Constitution I, III, IV, VII–XII and gather F02 acceptance evidence. Depends on T004 and T005a–T005c. Export target fingerprint, fixture revisions, API evidence and Android result. [SC-001–SC-003]

The owner authorized a new local F02/S4/S9 target. The infrastructure portion of T002 has passed under `homecare-f02`. T001 still requires evidence for test-account issuance, Android access and external effects. T004 is acceptance evidence after provisioning. Java, Android, reset and research-write readiness remain open. See [provisioning evidence](plan.md#provisioning-evidence).
