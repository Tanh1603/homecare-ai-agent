# HomeCare AI Agent — Tool Test Matrix (`21 × 9`)

**Test Suite:** `tests/unit/test_tool_gateway_matrix.py`  
**Gateway Implementation:** `src/homecare_ai/clients/homecare/gateway.py` (re-exported via `src/homecare_ai/tools/gateway.py`)  
**Observed Result:** **189/189 parametrized matrix cases PASS** + dedicated Circuit Breaker, Enum Boundary, Upstream Isolation, and Cancellation tests PASS (part of `404 passed, 6 skipped`).

## 1. Eight-Stage `ToolGateway` Middleware Pipeline

1. **Cancellation & Deadline Pre-Check** — aborts immediately (`RunCancelledError`) if `cancel_token` is set or `deadline_at` passed.
2. **Input Schema & Argument Validation** — rejects invalid inputs before touching network/breaker.
3. **Per-Upstream Circuit Breaker Gate** — short-circuits when upstream is `OPEN` (fails fast with structured error).
4. **Timeout & Read-Only Retry** — bounded timeout; retries transient transport errors and `{429, 502, 503, 504}` only; never retries `400/401/403/404` or `CancelledError`.
5. **Transport Execution** — `HomeCareClient.send_raw_get` (pure HTTP) or Web Search provider.
6. **Circuit Breaker Accounting** — records **1 failure per logical call** after retries exhaust; **never** counts `CancelledError`, `4xx`, or `InputSchemaValidator`.
7. **Output Projection & Enum Boundary Validation** — `safe_enum_label()` guards enum fields; free-text fields sanitized & bounded.
8. **Metrics & Telemetry** — emits `tool_calls_total`, `tool_latency_seconds`, `circuit_breaker_state`, `circuit_breaker_trips_total`.

## 2. Covered 21 Tools × 9 Failure/Success States

Every one of the **21 tools** is executed across all **9 states** (`21 × 9 = 189` cases):

| # | State | Expected Behavior Verified |
| --- | --- | --- |
| 1 | `ok` | Valid payload projected cleanly with sanitized free text and validated enums |
| 2 | `empty` | Empty list / missing optional fields handled without `KeyError`/`AttributeError` |
| 3 | `http_400` | Returns structured client error; no retry; does **not** trip circuit breaker |
| 4 | `http_401` | Returns auth error; no retry; does **not** trip circuit breaker |
| 5 | `http_403` | Returns forbidden error; no retry; does **not** trip circuit breaker |
| 6 | `http_404` | Returns not-found error; no retry; does **not** trip circuit breaker |
| 7 | `http_503` | Retried per read-only policy; after exhaustion counts as 1 logical breaker failure |
| 8 | `timeout` | Bounded timeout; counts as 1 logical breaker failure after retries exhaust |
| 9 | `malformed_json` | Gracefully caught and converted to structured tool error without crashing run |

### Tool Inventory (21 Tools)

| Domain / Upstream | Tools Covered |
| --- | --- |
| **Provider / Catalog** | `search_services`, `get_service_detail`, `get_provider_detail`, `get_provider_availability`, `search_providers` |
| **Commerce / Products** | `search_products`, `get_product_detail`, `list_orders`, `get_order_detail`, `check_part_compatibility`, `list_installation_services` |
| **Booking** | `list_bookings`, `get_booking_detail`, `get_booking_quote`, `list_warranties` |
| **Household / Devices** | `list_devices`, `get_device_detail`, `get_maintenance_schedule`, `list_addresses` |
| **Media / Search** | `resolve_attachment_read_url`, `web_search` |

## 3. Additional Contract Tests in `test_tool_gateway_matrix.py`

- **Single Logical Failure Accounting:** 3 retry attempts on `503` increment breaker failure count by **1**, not 3.
- **4xx & Cancel Exemption:** `400/401/403/404` and `asyncio.CancelledError` never advance circuit breaker failure counter.
- **Per-Upstream Isolation:** Tripping `commerce` breaker does **not** block `booking` or `household` calls.
- **Unknown Enum Guard:** Unexpected upstream enum values fall back safely via `safe_enum_label()` instead of passing raw untrusted strings or crashing.
