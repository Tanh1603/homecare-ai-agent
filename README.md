# HomeCare AI — modular service

Python modular monolith for HomeCare assistant flows. Java remains authoritative for business rules, authorization, transactions, and persisted outcomes. This repository contains AI-owned conversations, model orchestration, safe read tools, and scoped HomeCare REST clients; it does not invent the still-unverified Gateway identity or Java action APIs.

## 1. Kiến trúc và quyết định

Chọn **modular monolith Python** (FastAPI + Pydantic AI + HTTPX + SQLAlchemy + Alembic), một process AI, thay vì mỗi agent một microservice hoặc tự viết agent framework. Java HomeCare giữ nghiệp vụ, authorization, transaction và trạng thái chính thức. AI chỉ giữ hội thoại, run, evidence, checkpoint. Android gửi customer approval trực tiếp qua Gateway đến Java; không phê duyệt bằng nội dung chat. REST cho AI ingress và AI → Gateway; Java giữ gRPC/RabbitMQ hiện có. Không cần hoàn thiện E-commerce v0.2 ngoài các dependency của hành trình dịch vụ.

```mermaid
flowchart TD
  A[Android Manual or Chat] --> G[HomeCare Gateway]
  G --> J[Java domain services]
  G -. future scoped ingress .-> API[FastAPI conversation API]
  API --> C[Conversation store]
  C --> R[Shared agent runtime B/C/D]
  R --> L[Model factory: Ollama or OpenAI-compatible]
  R --> T[Typed read tools]
  T --> H[HTTPX allowlisted adapters]
  H --> G
  J --> D[(Java domain DB)]
  C --> P[(Dedicated AI PostgreSQL)]
  R -. future deferred checkpoint .-> X[Java-owned action protocol]
  X --> G
```

**Implemented:** `/health` and `/ready`; environment configuration; fifteen read tools registered through native Pydantic AI `FunctionToolset`; run-local opaque references and bounded evidence; owner-scoped conversation persistence; Alembic migration; B single agent and shared C/D worker runtime. **Not integrated or enabled:** public chat ingress, Gateway actor verification, Java-owned action execution, lifecycle writes, restart recovery, Android assistant, and the actual research runner. Unit tests use local HTTPX mocks and SQLite; they are not live HomeCare evidence.

## 2. Source layout

```text
homecare-ai-agent/
├── src/homecare_ai/
│   ├── main.py, config.py, database.py, observability.py
│   ├── agents/{model.py,context.py,runtime.py,outputs.py}
│   ├── clients/homecare/{client.py,errors.py,household.py,provider.py,booking.py,review.py}
│   ├── conversation/{schemas.py,service.py,repository.py}
│   └── tools/{toolsets.py,references.py,evidence.py,household.py,provider.py,booking.py,review.py}
├── migrations/{env.py,versions/0001_conversations.py}
├── research/          # F10 code deferred; protocol lives under docs/research/
├── tests/{unit,integration,e2e}/
├── specs/001-python-service-foundation/{spec.md,plan.md,tasks.md}
├── pyproject.toml, uv.lock, alembic.ini
└── architecture.md
```

The source tree contains implemented modules and required package markers. No public conversation router or action package is exposed until its external contracts are verified.

## 3. Khởi tạo trên Windows

From the existing `homecare-ai-agent` checkout:

```powershell
cd C:/Projects/homecare/homecare-ai-agent
if (!(Test-Path .env)) { Copy-Item .env.example .env }
uv sync --locked
uv run --locked python --version
uv run --locked pytest -q
```

Dependencies are recorded in `uv.lock`. `uv sync --locked` must succeed before development; no runtime provider call is needed for local unit tests.

```powershell
ollama pull qwen3.5:9b
ollama list
ollama ps
# Nếu Ollama chưa chạy, khởi động ứng dụng Ollama hoặc ollama serve.
Invoke-RestMethod http://127.0.0.1:11434/api/tags
uv run --locked python scripts/ollama_smoke.py
```

`ollama_smoke.py` checks a synthetic native tool call and structured output against the configured local Ollama model. It refuses non-local endpoints and does not contact HomeCare. There is no synthetic customer chat CLI yet; the application has not been verified against a running Gateway or Java environment.

Health server:

```powershell
uv run --locked uvicorn homecare_ai.main:app --host 127.0.0.1 --port 8000
# Terminal khác:
Invoke-RestMethod http://127.0.0.1:8000/health
```

Only `/health` and `/ready` are application endpoints. Chat routes remain closed until F03 verifies scoped identity through the Gateway.

## 4. Model-agnostic configuration

`.env` is runtime configuration. `LLM_PROVIDER` selects `ollama` or `openai-compatible`; `agents/model.py` owns the shared factory. No automatic provider fallback is configured. Use an already-installed local model for zero API spending; remote models remain disabled unless explicitly allowed by settings.

| Biến | Ý nghĩa |
|---|---|
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL` | Nguồn model, model ID bắt buộc, OpenAI-compatible base URL kết thúc `/v1` |
| `LLM_API_KEY` | Secret nếu cần; không log/đưa vào model context |
| `LLM_ALLOW_REMOTE` | Mặc định false, không tự cấp quyền gửi dữ liệu hoặc phát sinh phí |
| `LLM_TEMPERATURE`, `LLM_MAX_OUTPUT_TOKENS`, `LLM_TIMEOUT_SECONDS`, `LLM_RETRIES` | Sampling, giới hạn output, thời gian và retries ở Agent (SDK retries tắt) |
| `AGENT_REQUEST_LIMIT`, `AGENT_TOTAL_TOKEN_LIMIT`, `AGENT_TOOL_CALL_LIMIT`, `AGENT_RUN_TIMEOUT_SECONDS` | Shared budget trong một run kể cả worker; giới hạn token là số usage do framework ghi nhận, không phải hard spend cap |
| `HOMECARE_HTTP_READ_LIMIT` | Giới hạn HTTP reads trong một run |
| `HOMECARE_GATEWAY_URL`, `HOMECARE_HTTP_TIMEOUT_SECONDS` | Trusted config cho tích hợp sau F03; không được model quyết định |
| `AI_DATABASE_URL` | SQLite for isolated development tests; PostgreSQL for integrated execution |
| `RESEARCH_WRITES_ENABLED` | False bắt buộc trong bản này |

Sau F03 bổ sung `AI_TOKEN_ISSUER`, `AI_TOKEN_AUDIENCE`, `AI_JWKS_URL` theo contract thật, không suy diễn issuer. Sau F07 bổ sung `ACTION_POLL_INTERVAL_SECONDS`, `ACTION_POLL_TIMEOUT_SECONDS` và lease/deadline đúng spec. Không tạo settings chết cho module chưa triển khai. Khi freeze research, cùng provider/model digest/quantization/context/sampling/budget/hardware cho B/C/D; ghi manifest và không đổi giữa các run đối sánh.

## 5. Database

The service does not create schemas on startup. Use Alembic for a provisioned database; SQLite is used only by isolated unit tests.

```powershell
# Ví dụ với PostgreSQL cô lập đã provision, nhập DSN thật qua environment được bảo vệ.
# Không copy mật khẩu mẫu vào repo.
$env:AI_DATABASE_URL='postgresql+psycopg://USER:PASSWORD@HOST:PORT/homecare_ai'
uv run --no-sync alembic upgrade head
```

Migration hiện tạo hai bảng `conversations` (owner, trusted mode, version, busy) và `turns` (message_id, version, prompt, reply, usage, status). Unique `(conversation_id, message_id)` và `(conversation_id, version)` chống duplicate. Không lưu database Java, customer token, serial number hoặc raw provider payload. Khi vận hành thật, PII trong message/user-visible history vẫn cần retention, access control, encryption và export redaction. Migration được thử bằng SQLite, chưa chạy PostgreSQL. Cần quyền DB riêng, migration role và runtime role, không dùng credentials Java.

## 6. Kiểm thử và commit

```powershell
uv run --locked pytest -q
uv run --locked ruff check src tests migrations scripts
uv run --locked ruff format --check src tests migrations scripts
uv run --locked pyright src migrations tests scripts
```

The tests exercise deterministic code, local HTTPX mocks and SQLite. They do not claim a live Ollama or HomeCare run. Continue S1 structured-output/tool-calling and shared-usage checks against an installed free local model before runtime acceptance.

## 7. Tài liệu code

- `architecture.md`: module ownership, B/C/D runtime, and F01–F10 gates.
- `docs/architecture/`: Java ownership, lifecycle contracts, and research gates.
- `specs/001-python-service-foundation/`: canonical spec, plan, and tasks for this refactor.
