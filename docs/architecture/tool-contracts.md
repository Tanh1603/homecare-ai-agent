# Read-Only Business Tool Contracts (V2)

> **Status:** Active (V2) — Source of truth: `src/homecare_ai/tools/*.py`.

All **21 model-facing tools** are strictly **read-only**, registered as sequential Pydantic AI `FunctionToolset` entries in `tools/toolsets.py`. No mutation tools exist; customer writes occur via native Android screens.

## 1. Common Safety & Evidence Contract

- **Opaque actor-bound references (`ReferenceRegistry`):** Java UUIDs are replaced with random run-local tokens bound to `(resource_type, resource_id, actor_id)` before entering model context. Cross-actor or cross-type refs return `INACCESSIBLE` without calling Gateway.
- **Typed `ReadResult` statuses:** `OK`, `EMPTY`, `NEED_INPUT`, `INVALID`, `INACCESSIBLE`, `REAUTH_REQUIRED`, `UNAVAILABLE`.
- **Bounded projection:** Sensitive fields (raw tokens, contact details, private proofs, internal IDs) are stripped during projection (`tools/evidence.py`).
- **Saved address resolution (not a model tool):** `HouseholdClient.list_addresses()` and `get_address()` are called server-side in `conversation/api.py` (`_resolve_confirmed_area`) and `conversation/service.py` (`_build_turn_ui_blocks`). Address labels, street addresses, and phone numbers never enter the LLM prompt.

## 2. Registered Tools (21 Total)

### `device_reads` (`tools/household.py` — 5 tools)
1. `get_my_devices(page, size, status)` — List owned household devices (`ACTIVE` / `ARCHIVED` / `ALL`).
2. `get_device_details(device_ref)` — Read brand, model, type, and status for an owned device.
3. `get_care_history(device_ref, page, size)` — Read recorded care events for an owned device.
4. `check_warranty(device_ref, page, size)` — Read warranty records (never implies claim acceptance).
5. `get_maintenance_schedules(device_ref, page, size)` — Read periodic maintenance schedules and due dates.

### `service_reads` (`tools/provider.py` — 2 tools)
6. `search_services(category, query, provider_ref, page, size)` — Browse active, published service offerings (max page size 50), including `providerRatingAvg`, `providerReviewCount`, `durationMinutes`, `inspectionFeePolicy`, and `inspectionFeeWarning`.
7. `find_eligible_providers(category)` — Find qualified offerings for the server-confirmed `ConfirmedArea` (returns `NEED_INPUT` if no saved address is confirmed; never asserts time-slot availability).

### `lifecycle_reads` (`tools/booking.py` — 7 tools, `tools/review.py` — 2 tools, `tools/commerce.py` — 5 tools)
8. `list_service_requests(page, size)` — List customer-owned service requests.
9. `get_service_request(request_ref)` — Read details of a service request.
10. `list_quotations(request_ref, page, size)` — List quotations for a request (includes `totalDueAfterCredit`, `itemsTotal`, `inspectionFeeCredit`).
11. `list_bookings(page, size, status)` — List customer bookings.
12. `get_booking(booking_ref)` — Read booking details, work updates, and existing review.
13. `list_revised_quotations(booking_ref, page, size)` — List revised quotations for a booking.
14. `get_payment_summary(booking_ref)` — Read expected, collected, refunded, and outstanding payment totals.
15. `check_review_eligibility(booking_ref)` — Check whether a completed booking can be reviewed.
16. `get_service_review(booking_ref)` — Read an existing review for a booking.
17. `search_products(category, q, page, size)` — Browse catalog products & spare parts (includes `unitPrice`, `availableQty`, `ratingAvg`, `reviewCount`, `installable`).
18. `check_part_compatibility(product_ref, device_type, device_brand, device_model)` — Check spare-part compatibility against a specific appliance model.
19. `list_my_orders(page, size, status)` — List customer commerce orders (including COD/VNPay method and payment status).
20. `get_order_details(order_ref)` — Read detailed order lines, dispatch, and COD collection status.
21. `list_order_returns(order_ref, page, size)` — Read return and manual refund status (strips private proof URLs and PII).
