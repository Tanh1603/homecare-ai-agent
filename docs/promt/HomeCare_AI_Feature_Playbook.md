# HomeCare AI — Feature Delivery Playbook

**2026-12-05 owner-approved lifecycle rebaseline:** Keep F01 and existing F02 evidence. F02 now requires a complete isolated Manual paid-repair journey, and F03–F10 retain IDs with expanded lifecycle scope. The seven-tool/request-only limits and fixed intake study counts later in this historical playbook are superseded by the [approved lifecycle audit](../discovery/lifecycle-scope-change-2026-12-05.md), [F02 specification](../../specs/002-isolated-homecare-research/spec.md), and pilot-calibrated research protocol. Do not enable research writes before G1/G2.

**Bản tổng hợp phát triển dự án | 2026-12-02 | Markdown**

Mục đích: chuẩn hóa cách triển khai `homecare-ai-agent` cùng các thay đổi cần thiết ở Java, Android và hạ tầng nghiên cứu. Đây là tài liệu hướng dẫn thực thi, không thay thế Constitution hoặc các spec/plan/tasks chính thức. Giữ nguyên F01–F10, S1–S9, R01–R03, G1–G3; không tạo thêm phase chuẩn bị hay chia nhỏ thành hàng chục feature mới.

## 0. Cách sử dụng và trạng thái đầu vào

- Phase 00–07 đã được báo cáo phê duyệt và đóng. Constitution 1.0.0 được báo cáo ratify ngày 2026-12-02; Principle II giao quyền chọn tool và resume cho Agent, Principle III bắt buộc xác minh signature, trusted issuer, audience, expiry, scope và actor binding.
- F01 được người dùng xác nhận hoàn thành. Báo cáo kỹ thuật gần nhất trong cuộc trao đổi trước đó xác minh T001–T008 local; chưa cung cấp log exact-SHA CI của T009/T010. Đọc trạng thái và evidence mới nhất trong checkout trước khi coi F01 accepted; không làm lại phần đã chứng minh, không tự đánh dấu CI pass. Nếu còn thiếu, xử lý gate còn lại song song với phần việc không phụ thuộc; không coi gate là đã qua.
- Trạng thái triển khai F02–F10, spike và research gates chưa được xác minh độc lập ở lượt tổng hợp này. Agent phải inspect thực tế thay vì giả định tất cả đều chưa làm hoặc đã làm.
- Ưu tiên model miễn phí có sẵn cho S1, chi phí USD 0, không paid fallback. Chỉ sử dụng provider/model đã được xác minh miễn phí và được phép dùng. Không chọn model cuối cùng cho khóa luận lúc này.
- Chưa có target nghiên cứu nào được xác minh/ghi nhận approval trong tài liệu đã đọc. Hướng đề xuất: provision local isolated HomeCare mới, reuse Compose, Supabase, seed và E2E hiện có, không dùng shared dev/prod data.
- Local commit theo từng feature được người dùng yêu cầu. Không tự push, publish, tạo remote, mua API credit, thay đổi production hoặc vượt gate nghiệp vụ/nghiên cứu.
- Các file upload là snapshot: một số file (AGENTS, constitution, project-setup, roadmap) vẫn có trạng thái draft/approval cũ. Báo cáo sau đó ghi nhận các approval; đối chiếu file hiện hành, không ghi đè bản đã ratify bằng snapshot cũ.

**Cách chạy:** gửi prompt M00 một lần, sau đó gửi prompt của feature/spike đang đủ dependency; hoặc cho Agent tự chọn theo M00. Bản `HomeCare_AI_Agent_Prompts_EN.md` chỉ chứa prompt, phù hợp khi muốn tiết kiệm token. Không paste tất cả prompt vào một lượt nếu chỉ triển khai một feature. Mỗi feature kết thúc bằng code, kiểm thử, fix lỗi, review, bằng chứng và commit. Những gate cần owner quyết định không bị xóa bỏ.

## 1. Baseline dự án và phạm vi sản phẩm

| Repo / khu vực            | Trách nhiệm                                                                                                                              |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `homecare-ai-agent`      | FastAPI, Pydantic AI, conversation, model tools, policy, checkpoint, usage, research runner; chứa canonical Spec Kit artifacts            |
| `homecare-api`           | Gateway, identity, Household, Provider, Booking, domain authorization, action ledger, transaction, outbox; cấu hình hạ tầng liên quan |
| `homecare-mobile`        | Android Kotlin/Compose hiện tại, Manual và Chatbot, saved-address picker, customer decision, UI telemetry                               |
| Root HomeCare docs / infra | Runbook E2E, nguồn quyết định D-10, topology và nghiên cứu; chỉ sửa khi slice cần và được phép                              |

Checkout AI đã được xác định là `C:/Projects/homecare/homecare-ai-agent`. Tìm các checkout còn lại từ workspace và Git metadata; không giả định branch sạch hoặc ghi đè thay đổi người dùng. Tên repo khác, nếu có, theo checkout thật. Không kéo domain code Java vào Python.

### 1.1. Bốn điều kiện

| ID | Cấu hình                                                                | Vai trò nghiên cứu                               |
| -- | ------------------------------------------------------------------------- | --------------------------------------------------- |
| A  | Manual, Android → Gateway → Java, không LLM                            | Study B baseline; phải hoạt động khi AI offline |
| B  | Một generalist agent tự chọn business tools                            | Baseline AI mạnh                                   |
| C  | Orchestrator điều phối generalist workers theo nhu cầu                | Đối chứng workflow/delegation                    |
| D  | Cùng orchestrator, worker Device/Diagnostic/Recommendation chuyên biệt | Đánh giá role specialization                     |

C và D dùng chung code, routing instructions, delegation names/objectives, history projection, output schemas, tool grants, retry/stop policy, model settings và budget. Chỉ worker role instruction text được thay đổi. Manifest so sánh phải normalize nhãn điều kiện và metadata riêng của run, không bỏ qua bất kỳ trường hành vi nào. B/C/D dùng cùng business tools, dữ liệu, policy, model/settings, response contracts và task accounting; B không cần delegation. Không ép gọi mọi worker. Diagnostic worker chỉ đọc context, không có business tool riêng. Worker không ghi nghiệp vụ, không approve và không delegate tiếp. Primary agent là nơi tự chọn action, không phải Android hay hard-coded pipeline.

### 1.2. J1–J6 — năng lực khách hàng

| Journey | Kết quả có thể đạt                                                                                                      | Không được tuyên bố / làm                                                              |
| ------- | ----------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| J1      | Xem thiết bị sở hữu và lịch sử chăm sóc                                                                              | Truy xuất thiết bị người khác, suy đoán khi API lỗi                                  |
| J2      | Trả lời status/type/dates bảo hành đã ghi nhận                                                                         | Cam kết claim được chấp nhận                                                            |
| J3      | Hỏi triệu chứng, làm rõ, hướng dẫn an toàn, đề xuất liên hệ kỹ thuật; không bắt buộc đăng ký thiết bị | Chẩn đoán chắc chắn từ mô tả, hướng dẫn sửa nguy hiểm                            |
| J4      | Tìm dịch vụ và offering/provider phù hợp vùng phục vụ, qualification                                                 | Đánh đồng catalog với eligibility, khẳng định còn lịch kỹ thuật                   |
| J5      | Gửi một directed quote-required Service Request sau approval                                                                | Tạo lịch hẹn chắc chắn, thanh toán, fixed-price order, warranty claim, quote acceptance |
| J6      | Reject/expiry/cancel/supersede/failure/UNKNOWN, khôi phục kết quả và Manual an toàn                                     | Tạo lại request khi chưa chứng minh action cũ không commit                              |

MVP đánh giá máy lạnh gia đình, hội thoại tiếng Việt. Không mở rộng RAG/vector DB, web search agent, đa phương thức, tự động thanh toán, dispatch, quote acceptance hoặc production rollout. Đọc thêm `docs/product/mvp-scope.md`, `user-journeys.md` và `vision.md` trong repo khi triển khai.

## 2. Kiến trúc mục tiêu và chuẩn code

```mermaid
flowchart LR
  Android[Existing Android: Manual and chat] --> GW[Gateway]
  Runner[Study A runner / separate customer client] --> GW
  GW -->|Manual and customer decisions| Java[HomeCare Java domain services]
  GW -->|Scoped chat ingress| AI[FastAPI + Pydantic AI B/C/D]
  AI -->|Allowed typed reads and action IDs| GW
  AI --> Model[Configured model endpoint]
  AI --> AIDB[(AI-owned PostgreSQL)]
  Java --> JDB[(Java domain DB and action ledger)]
  Android --> Evidence[Restricted evidence export]
  AI --> Evidence
  Java --> Evidence
  Evidence --> Scorer[Research scorer / analysis]
```

Một deployable Python modular service, không một microservice cho mỗi Agent. Chia package theo feature; tránh generic framework, nhiều tầng BaseAgent, duplicate DTOs không cần thiết. Python không truy cập trực tiếp database Java; evaluator/reset operator có quyền riêng, ngoài Agent. Manual không phụ thuộc health, DB hay model của AI.

### 2.1. Target folder (đề xuất, không scaffold toàn bộ)

```text
homecare-ai-agent/
├── AGENTS.md                      # rules + skill routing
├── README.md
├── .agents/skills/                # installed Spec Kit; preserve
├── .specify/memory/constitution.md
├── .specify/templates/            # preserve approved TDD rules
├── .github/workflows/ci.yml
├── .python-version
├── .gitignore
├── .env.example                   # keys only, no real secrets
├── pyproject.toml
├── uv.lock
├── docs/
│   ├── architecture/              # system, agent, tools, execution contracts
│   ├── discovery/                 # source audit, capability matrix
│   ├── engineering/               # setup, conventions, spike plan/evidence
│   ├── planning/                  # catalog, dependencies, readiness, traceability
│   ├── product/                   # vision, scope, journeys
│   └── research/                  # protocol, dataset, metrics, experiments, analysis
├── specs/                         # one spec/plan/tasks set per approved feature
│   └── 001-python-service-foundation/
├── src/homecare_ai/
│   ├── __init__.py
│   ├── main.py                    # app, health, router wiring, lifespan
│   ├── config.py                  # validated runtime settings (when needed)
│   ├── security.py                # trusted identity and scope
│   ├── conversation/              # router, schemas, service, persistence
│   ├── agents/                    # runtime, single, orchestrator, worker factory
│   │   ├── contracts.py           # typed context, output, delegation
│   │   ├── budget.py              # shared task accounting
│   │   └── prompts/               # common, single, orchestrator, generalist,
│   │                              # device, diagnostic, recommendation
│   ├── tools/                     # six reads + deferred mutation, typed references
│   ├── policy/                    # shared authorization, safety, validation
│   ├── integrations/homecare/     # HTTPX, Household/Provider/Booking, safe DTOs
│   ├── actions/                   # checkpoint, registration, polling, recovery, rendering
│   ├── persistence/               # engine/session, AI-owned DB models as needed
│   └── telemetry/                 # events, usage, redaction, correlation
├── migrations/                    # Alembic, add with first persisted slice
├── alembic.ini
├── research/                      # separate from customer request path
│   ├── configs/                   # trusted condition and budget manifests
│   ├── datasets/dev/              # non-held-out examples only
│   ├── datasets/pilot/            # controlled access as applicable
│   ├── fixtures/                  # references; reset privilege stays outside runtime
│   ├── runner.py
│   ├── scripted_customer.py
│   ├── evidence.py
│   ├── scorer.py
│   ├── metrics.py
│   ├── analysis.py
│   └── study_b.py
├── tests/                         # keep existing test_health.py; organize as grows
│   ├── unit/
│   ├── integration/
│   └── e2e/
├── scripts/                       # only useful reproducible commands
└── Dockerfile                     # when deployment feature needs it
```

Giữ cấu trúc F01 đã tồn tại; không di chuyển file chỉ để giống cây này. Có thể gộp module nhỏ (ví dụ device/warranty hoặc repository/checkpoint) và chỉ tách khi cần. Không tạo file rỗng. Migrations chỉ quản lý DB AI. Held-out cases, đáp án, identity/consent linkage và participant data được lưu riêng, không commit vào repo tuning; export phải có kiểm soát truy cập.

### 2.2. Stack và dependency policy

| Nhóm             | Baseline / lựa chọn                                                                                                                    |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| Python foundation | Python 3.12.16, uv 0.13.8, uv_build 0.13.8 theo báo cáo F01; FastAPI, plain Uvicorn                                                    |
| Checks            | Pytest, HTTPX test support, Ruff lint/format, Pyright (engine 1.1.414 được báo cáo), CI GitHub Actions                              |
| AI                | Pydantic v2, Pydantic AI và provider extra tối thiểu sau S1; không pin version suy đoán                                            |
| Integration       | HTTPX, JWT library chỉ khi F03 cần và verified contract                                                                               |
| Persistence       | PostgreSQL, SQLAlchemy, Alembic, một compatible driver sau validation                                                                   |
| Research          | Stdlib trước; research dependency group khi cần, Pandas/SciPy/Pydantic Evals chỉ khi justified; OpenTelemetry/exporter tùy nhu cầu |

Không nâng cấp vì cảnh báo đơn thuần hoặc thêm package vì feature tương lai. Lock update trong slice có lý do; check dùng `uv lock --check`, `uv sync --locked` và `uv run --no-sync`; đối chiếu exact F01 quickstart hiện hành. CI offline tests không cần model secret. Integration job riêng khi có infrastructure. Test code cùng mức type checking phù hợp, giữ local/CI tương đương.

### 2.3. Configuration, privacy, operations

Tên cấu hình dưới đây là **đề xuất**; chốt theo source hiện tại và hợp đồng F03. Dùng env/approved secret store, không tự động in env, token, URL chứa password, dump JWT hoặc copy `.env` thật.

```dotenv
HOMECARE_ENVIRONMENT=
AI_DATABASE_URL=
HOMECARE_GATEWAY_URL=
MODEL_ID=
# provider-specific credential variable only when required
# research write flag: default disabled; final name defined by the feature
```

- `.env.example` chỉ chứa tên/placeholder không secret. Model-facing context không chứa transport credential, actor headers thô, địa chỉ chính xác, contact, serial, private notes hoặc dữ liệu ngoài task. Java canonical view có thể hiển thị địa chỉ cho đúng khách hàng; không chuyển qua model.
- Validate environment/URLs, deadline/timeouts, retry/backoff, polling và scope trước khi side effect. Không đoán numeric caps nghiên cứu; pilot freeze. Read retries chỉ transient và bounded, không retry denial/invalid. Tất cả retries thuộc task ledger.
- `/health` là liveness HTTP 200 `{"status":"ok"}`; readiness downstream chỉ thêm khi cần, không làm Manual phụ thuộc AI. Log structured events, correlation IDs, safe error codes. Không suy luận success từ LLM.
- Dùng môi trường isolated thật và synthetic records; nếu credentials/authority chưa có thì local fixture hoặc read-only tests, ghi trạng thái blocked. Không tạo JWT tin cậy giả để bypass.

### 2.4. API, tool và database boundary

Gateway-relative **proposed** paths dưới `/api/v1`; verify source và implement theo canonical spec, không coi chúng là endpoint đã chạy:

| Caller                | Operation                                                                             | Authority                                                                     |
| --------------------- | ------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| Android/Study A → AI | POST `/ai/conversations`, GET `/ai/conversations/{id}`                            | owner-bound conversation                                                      |
| Android/Study A → AI | POST `/ai/conversations/{id}/messages`, GET `/ai/conversations/{id}/runs/{runId}` | typed turn, expected version, idempotent message ID, status                   |
| AI → Booking         | POST `/research-actions`                                                            | scoped workload + delegated customer, stable registration key                 |
| Customer → Booking   | GET `/research-actions/{id}`; POST `.../decision`; POST `.../close`             | personal JWT, canonical digest, exact action; approve/reject/cancel/supersede |
| AI → Booking         | POST `/research-actions/{id}/execute`; GET `/research-actions/{id}`               | registered workload/action binding; execute ID only                           |

All actor identity comes from verified credentials, never model-supplied actor ID. Existing domain API paths below are source-audited mappings, runtime verification pending unless evidence says otherwise.

| Business tool               | Java GET/POST mapping                               | Safe semantics                                                                                     |
| --------------------------- | --------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| `get_my_devices`          | Household GET `/devices`                          | optional household/status, paged owned device refs                                                 |
| `get_device_details`      | GET `/devices/{deviceId}`                         | owned detail and evidence version/ETag; no serial/owner ID                                         |
| `get_care_history`        | GET `/devices/{deviceId}/care-history`            | paged kind/title/date                                                                              |
| `check_warranty`          | GET `/devices/{deviceId}/warranties`              | recorded category/status/verification/validity/dates; unknown vs claim                             |
| `search_services`         | Provider GET `/services`                          | active catalog, paged; no guaranteed coverage                                                      |
| `find_eligible_providers` | GET `/services/eligible`                          | category + verified area, paired eligible offering/provider; nonpaged, bounded/incomplete explicit |
| `create_service_request`  | proposed Booking register/decision/execute protocol | only mutation, directed `PAID_REPAIR` + `QUOTE_REQUIRED`, Java command owns transaction        |

Address selection: existing Android picker and Household GET `/addresses`, `/addresses/{addressId}`. Resolve owner and confirmed area using scoped identity, issue opaque refs; don't add an eighth LLM tool just for selection. Model sees safe area + ref. `PageIn` per approved DTO mapping (page starts 1, size 1–100, default 20; verify source), no paging on nonpaged tools. Preserve `OK`, `EMPTY`, `NEED_INPUT`, `INVALID`, `INACCESSIBLE`, `UNAVAILABLE`; unknown/foreign references return safe non-disclosing error, restricted audit can distinguish. No hallucinated zero fee: missing ≠ explicit zero. Never infer eligibility from first empty page or truncated list.

AI DB owns conversation, typed messages, version, task/run, selections, model history, deferred invocation, stable registration key, Java action ID, lease, usage and sanitized traces. Start with smallest suitable records; table names `conversations`, `messages`, `runs`, `task_usage`, `pending_actions` are illustrative, not mandatory. PostgreSQL constraints and atomic updates protect concurrent writes. Java owns device/address/warranty/history, offering/provider qualification, Service Request, action ledger and transactional outbox. AI cannot modify those directly.

## 3. Autonomous delivery standard

### 3.1. Workflow and Definition of Done

1. Inspect Git status, current artifacts and accepted evidence. Select one unblocked feature from catalog. Run only authorized prerequisite spikes. Separate contract prerequisite, local start, and integrated acceptance.
2. Invoke installed `using-superpowers`; `brainstorming` for actual design gaps, not rediscovery. Use `writing-plans` to improve canonical Spec Kit tasks. Resolve exact skill names from local installation; do not reinitialize Spec Kit or pretend a missing skill ran.
3. Spec Kit: `speckit-specify` → `speckit-clarify` only if needed → `speckit-plan` → `speckit-checklist` → `speckit-tasks` → `speckit-analyze`. Review material findings. One canonical `spec.md`, `plan.md`, `tasks.md`; additional artifacts only if required. Existing approved feature design is delegated for routine decisions, not blanket approval of new behavior.
4. Run `speckit-implement` as sole execution driver. Use Superpowers TDD with meaningful RED before changed behavior, GREEN unchanged assertion, then refactor. Fix root cause via `systematic-debugging`; don't disable checks, hide warnings or loosen acceptance to pass. Tests for the affected boundary, not just unit mocks.
5. Apply Ponytail full throughout: delete unnecessary complexity; reuse existing/native tools; standard library first; add smallest dependency only when needed; justify shortcut and upgrade trigger. No weakened security, domain guarantees, research controls or tests.
6. Code review (`requesting-code-review`, `receiving-code-review` where available), resolve findings, rerun fresh verification (`verification-before-completion`). If no independent reviewer available, record limitation; do not claim independent review.
7. Evidence and commit: mark only supported task completions; check diff, lock, migrations, secrets, scoped changes. One atomic complete feature commit per affected repo, link related commit SHAs in canonical artifacts. If CI requires publication not authorized, report gate pending; don't assert accepted. If local candidate is complete but integration pending, commit only a coherent verified local milestone if needed with explicit pending status; avoid task-by-task or broken commits. No destructive Git operations or staging unrelated changes.
8. Advance to next eligible work, not necessarily numeric ID. Report blockers and continue independent slices. Do not repeatedly ask for routine plan approval; material domain/security/ethics/spend decisions still require authorized owner. No production enablement.

Evidence format (small, store sanitized logs or references): feature/spike ID, target environment, Git revision(s), versions, command & exit status, RED/GREEN/test cases, result/correlation IDs, relevant before/after state, missing evidence, deviations, reviewer, next dependency. Track `PLANNED`, `IN_PROGRESS`, `BLOCKED`, `LOCAL_VERIFIED`, `INTEGRATED_VERIFIED`, `ACCEPTED` separately. Do not equate local code commit with research-ready. Acceptance record may refer to exact tested SHA instead of claiming a subsequent metadata commit was tested. Canonical status updates in existing docs; no duplicate tracking system.

### 3.2. Testing matrix and quality bar

| Layer                   | Evidence                                                                                                                         |
| ----------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Offline unit            | fake model, fake HTTP transport, typed validation, policy, errors, usage, deterministic clock; no secret/spend                   |
| Persistence/transaction | real disposable PostgreSQL, constraints, migration, rollback/restart/concurrency; no production DB                               |
| Integration             | real isolated Gateway/Java, real scoped Auth and readback, queue/outbox isolation; authorized engineering tests only             |
| Android E2E             | existing app, actual Manual and B/D flows, owner decisions, recovery/render, same backend; synthetic users                       |
| Research                | reproducible fixture, manifest, actual Java persisted evidence, ethics/pilot/freeze gates; sandbox excluded from primary results |

Verify IX TDD/evidence, X minimal scope, XI privacy/safety for every slice. I–IV Java/customer authority and Manual; V–VI shared contracts/controlled role delta; VII–VIII actual HomeCare and reproducibility; XII D-10/readiness. Consult ratified current file for authoritative text.

### 3.3. M00 — Master prompt (English)

<!-- PROMPT M00 -->

```text
Continue HomeCare AI using the approved F01–F10 roadmap. Preparation is closed. Use autonomous feature delivery; routine in-scope requirements, plan and implementation decisions are delegated. Do not amend the constitution or bypass domain/research gates.

Read AGENTS.md, ratified constitution, feature-catalog, dependency-map, roadmap and spike-plan. Inspect current Git state, accepted evidence and existing specs. F01 is owner-reported complete; verify recorded acceptance without repeating proven work. If exact-SHA CI is missing, keep that gate pending. Load only documents relevant to the selected feature. Use canonical repository paths, not stale snapshots.

For each eligible feature:
1. Check dependencies, actual source and authorization. Run only authorized prerequisite spikes. Distinguish fixture/local readiness from real integration.
2. Invoke installed Superpowers using-superpowers; brainstorming for material design gaps, writing-plans for canonical task quality. Apply Ponytail full. Resolve actual installed skill names; do not reinitialize Spec Kit or pretend execution.
3. Use speckit-specify, clarify only when needed, plan, checklist, tasks and analyze in supported order. Keep one canonical spec.md, plan.md and tasks.md per feature. Resolve material findings; no duplicate plans.
4. Use speckit-implement as the sole implementation driver. Apply TDD RED-GREEN-refactor, systematic-debugging for failures, code review and receiving-code-review. Fix root causes and findings, rerun affected checks, then fresh verification-before-completion.
5. Check scope, dependencies, lock, security, privacy, constitution and actual acceptance at the affected boundary. Record commands, results, evidence references, remaining blockers and feature status. Never weaken tests or fabricate evidence.
6. Commit one coherent complete feature per affected repo, include tests and required docs, link related SHAs. Preserve unrelated user changes. Local feature commits authorized; no destructive Git operations, unauthorized push/publication or remote creation. If integrated acceptance remains blocked, label any coherent local candidate explicitly; never mark it accepted.
7. Continue independent eligible work. Stop for missing permissions, material requirement/architecture changes, identity/freshness/domain-owner decisions, D-10, destructive operations, spending, ethics or research data collection. Report exact blocker and required decision, not routine questions.

Use one FastAPI/Pydantic AI service, minimal package-by-feature layout. Java owns business rules and transactions. Customer decides directly in Java; agent autonomously selects tools and resumes approved ID. Keep fresh Manual independent, block linked unresolved resubmission. B/C/D share business contracts and policy; C/D vary only worker instructions. Instrument owning features. Use isolated real HomeCare for integration; sandbox is development only.

S1: existing verified free model only, USD 0, no paid fallback, bounded 10 requests/20,000 metered tokens across delegation and retries; offline validation first. Never expose credentials. Do not run other live/paid models without applicable approval. No study writes before G1/G2, no held-out collection before G3, no participant collection without ethics/consent. Do not claim both studies completed from fixtures.

After each feature report ID, status, changed files, actual tests and fixes, evidence, commit SHA(s), blockers and next eligible feature. Use feat(scope): Fxx concise outcome; test/chore/docs for standalone validation as appropriate. Continue within the authorized execution session; do not promise unattended background work.
```

## 4. Dependency and readiness map

| Work | Start / local prerequisite                                 | Integrated acceptance / decision                                                 |
| ---- | ---------------------------------------------------------- | -------------------------------------------------------------------------------- |
| F01  | approved bootstrap                                         | exact Python/lock/local checks and CI same SHA; reported complete, verify record |
| F02  | local infra access; provision first                        | S9 resets and actual Manual, separate target and credentials                     |
| F03  | F02 provisioned Gateway, S4                                | verified issuance + owner-approved identity contract, negative tests             |
| F04  | F01 + S1 offline/native evidence; S2 informs persistence   | F02/F03 actual reads, budget and restart                                         |
| F05  | F04, S1/S3; S2 for history/resume implications             | C/D manifest parity, actual read trajectories/shared ledger                      |
| F06  | S5/S7 controlled candidate seam, domain freshness decision | F02/F03, actual Booking tests under authorized engineering scope                 |
| F07  | F04/F06 contracts, S2/S6/S8; fixtures early                | F03/F06 actual actions; shared B/C/D action parity requires F05 integration      |
| F08  | approved F04/F06/F07 UI contracts; fixtures early          | F02/F03/F04/F05/F06/F07, B and D actual Android + Manual offline                 |
| F09  | event schema early; instrumentation in owners              | F02/F03/F05/F07/F08, authoritative joins and export                              |
| F10  | scenario/scorer contracts early                            | F02/F05/F07/F09 + evidence, actual engineering acceptance fixture                |

F02 provisioning enables S4/S9; S9 validates F02, not a circular prerequisite. S5/S7 validate a candidate Java seam before full F06 acceptance; S6/S8 use candidate/verified ledger and checkpoint after S5/S2 and inform final F07, not after full research readiness. F05 can be developed from verified F04 local slice, but integrated sign-off must reflect actual dependencies. Run S9 final verification again when later integration changes isolation/Manual behavior. F09 must not postpone instrumentation. G2 uses controlled engineering evidence, not already-enabled study writes; obtain authority for such tests first. Dependency graph is a proposed integration sequence, not a measured duration-based critical path.

```mermaid
flowchart TD
  F01 --> S1 --> F04
  S1 --> S2
  S1 --> S3
  F02P[F02 provision] --> S9 --> F02A[F02 acceptance]
  F02P --> S4 --> F03
  F03 --> F04
  F04 --> F05
  S3 --> F05
  S2 --> F05
  F02P --> S5
  F02P --> S7
  S5 --> F06
  S7 --> F06
  F03 --> F06
  F06 --> S6 --> S8
  S2 --> S6
  S2 --> S8
  S8 --> F07
  F04 --> F07
  F05 --> F08
  F07 --> F08
  F05 --> F09
  F08 --> F09
  F09 --> F10
  F02A --> G2
  F10 --> G2
  G1 --> W[Research writes enablement]
  G2 --> W
  W --> R02[Both pilots]
  R01[Ground truth, ethics, recruitment, capacity] --> R02
  R02 --> G3[Freeze]
  G3 --> R03[Both studies and analysis]
```

### 4.1. Gate definitions

- G1: formal D-10 reconciliation by Product/Booking/domain owners, record approved authority and exact scope. Architecture approval is not permission to open study writes.
- G2: runtime sign-off by API/Platform/Android/Research: isolated reset, scoped identity, Provider freshness, durable Booking transaction/recovery, customer-direct decision, J1–J6, Manual offline, actual Android B/D, correlated evidence. Controlled engineering tests on isolated/disposable target may supply prerequisite evidence under applicable permissions. Never infer sign-off from unit mocks.
- G3: after both pilots, freeze model/settings, dataset/rubric, scenario-family split, task deadlines, reconciliation window, budget accounting, randomization, reviewers, recruitment, ethics/consent, pricing and missingness/statistical rules. Study write enablement requires G1 AND G2; held-out collection requires G3 and applicable ethics/budget permission.

## 5. Implementation features — scope, code, acceptance and prompts

### F01 — Reproducible Python Service Foundation (owner-reported complete)

**Owner:** AI; P0/S. Prerequisite of S1. User outcome: run service from clean checkout with stable Python/lock, health endpoint, quality and CI. Files from approved plan: `.python-version`, `.gitignore`, `pyproject.toml`, `uv.lock`, `src/homecare_ai/{__init__,main}.py`, `tests/test_health.py`, `README.md`, `.github/workflows/ci.yml` and existing `specs/001-python-service-foundation/`.

Acceptance: exact Python 3.12.16 / uv 0.13.8 per plan, locked sync unchanged lock, HTTP 404 RED → same test 200 exact JSON GREEN, lint/format/type/test, reject incompatible interpreter and stale lock, dynamic-port own process startup and failed connection after shutdown, clean checkout and actual CI on accepted SHA. Review no secrets or cross-repo changes. T001–T008 reported pass; T009/T010 not independently confirmed. Record Starlette deprecation without speculative update. No need to bootstrap again.

<!-- PROMPT F01 -->

```text
Verify F01 — Reproducible Python Service Foundation status from the current canonical spec/plan/tasks/quickstart and recorded evidence. Owner reports F01 complete; do not repeat or rebuild accepted work. Preserve exact Python 3.12.16, uv 0.13.8, lock, RED/GREEN and existing implementation. Check T009/T010 accepted-SHA CI and final review evidence. If missing, record pending and complete only authorized verification; do not publish without permission or invent CI results. Confirm /health is process-only, no credentials/downstream calls. Preserve the existing Starlette warning unless a concrete regression requires change. Move to eligible S1/F02 without rerunning proven tasks.
```

### F02 — Isolated HomeCare Environment & Manual Baseline

**Owner:** Platform/API + Android + Research; P0/L. Provision can start independent of F01. F02 accepted after S9, not before. First usable outcome: real Java HomeCare with synthetic accounts, repeatable reset and Manual request on actual Android when AI is offline.

**Implementation:** inspect existing Compose, effective service/volume/network names (including explicit `homecare-shared`), ports, external dependencies, Supabase identity and E2E runbooks. Suggested sources discovered in project index (verify actual files): `homecare-api/supabase/config.toml`, `seed.sql`, `seed_rbac_organization.sql`, `docs/e2e/README.md`, Android `E2eTestSupport.kt`. Reuse existing config/seed where safe, create a distinct research Compose project (proposed `homecare-research`). Project name alone does not override explicitly named or external volumes/networks. Isolate PostgreSQL domain and AI DB/roles, Auth/JWKS, Redis, RabbitMQ, queues, outbox consumers, external callbacks and notifications. Avoid shared secrets and prod URLs. Reset operator has distinct authorization; Agent cannot reset.

- Seed two synthetic personal customers, owned/foreign/inactive addresses, devices and no-device task, history/warranty variants, eligible/ineligible/out-of-area offerings, quote-required candidate and required org/provider actors. Use supported identity provisioning; no trusted fake JWTs. Record fixture version, hashes, reference clock and initial-state predicates.
- Stop new work, drain or isolate prior queued effects, export sanitized prior evidence, reset state, verify actual APIs/readback. Reset includes AI/checkpoints when present. Guard reset commands against wrong namespace/target; never delete broad Docker resources.
- Run real Manual quote-required intake with owned address, optional device, eligible selected provider and preferred window; check persisted awaiting-provider request, actual UI result and negative cases. Manual uses own customer authority; no AI approval ledger. Quotation acceptance remains outside AI MVP; existing core E2E gate follows `core-readiness.md` and owner scope.
- Evidence: two equal logical initial states, no leaked messages/effects, correct readback, denied cases no request, Android with AI service unavailable. Document non-secret topology, setup/provisioning/reset commands and teardown. S9 supplies exit proof.

**Code/doc ownership:** infrastructure scripts/Compose overrides in owning repo, fixture/provision scripts, runbook and integration evidence; no Python agent code or separate mock backend.

<!-- PROMPT F02 -->

```text
Implement F02 — Isolated HomeCare Environment & Manual Baseline. Apply M00. Read core-readiness, data-ownership, project-setup, core-audit and S9. No existing research target is verified; provision a new local isolated target using existing Compose/Supabase/E2E mechanisms, subject to infrastructure permissions. Inspect actual config.toml, seed scripts and docs/e2e/README.md where present.
Use a distinct project namespace (candidate homecare-research); verify effective network/volume/port names, external dependencies, isolated PostgreSQL roles/databases, Redis, RabbitMQ, Auth/JWKS, AI state and outbox/external effects. Do not reuse shared/prod data or credentials. Provision synthetic personal customers and provider/org fixtures through supported auth; never bypass JWT verification. Keep reset authority outside AI. Add guarded seed/reset/readback and export-before-reset procedures with reference clock and version/hash.
Run authorized S9: two matching initial-state checks; no cross-run effects; actual Android Manual quote-required request with AI offline, no-device/owned-device and owned/foreign/inactive address cases, correct persisted awaiting-provider outcome and visible confirmation. Verify negative side effects. Record non-secret setup/account provisioning/reset/teardown references. Do not claim S9 from mocks or skip unresolved core gate. Engineering tests only; no study writes. Commit the verified F02 slice, label any missing runtime acceptance and continue independent work.
```

### F03 — Scoped Identity through Gateway

**Owner:** Gateway/Platform + Java, AI, Android; P0/L. Requires isolated target and S4. Identity owner must approve issuer/JWKS, audience, token exchange/issuance, TTL, scope, refresh/revocation and workload/action binding. Do not invent identity contract or propagate broad customer token to AI.

**Implementation:** Gateway authenticates customer, forwards signed audience-restricted identity to AI; constrained delegated personal reads and registration verified by receivers; background action-bound workload for status/approved-ID execution. Java uses verified subject/registered actor, not caller user ID header. Android and separate scripted customer send their own JWT directly for decision/close. Authorize owner-scoped conversations and resource refs. Reject organization scope for personal journeys. No generic admin/service token that can call Manual create. Distinguish credentials from model deps; keep raw claims and secrets out of logs/context. Implement minimum Gateway routes/grants; deny unavailable/unimplemented routes until F06 exists and gate allows.

Acceptance: real accepted correct scope/actor operations, wrong signature/issuer/audience/expiry/scope/actor/workload, missing/forged identity, cross-owner conversation/read/action, personal/org negative cases; AI denied approve/reject/close and unrestricted Manual writes, customer cannot execute as workload; expiry/refresh and reauthentication. Repeat denied action cases when F06 endpoints exist. Verify transport credentials are not forwarded to model. S4 matrix + actual Gateway/Java/AI boundaries.

**Code:** Gateway identity integration and downstream security, AI `security.py`, minimal scoped dependencies/client and policy, shared test fixtures; Android reuses customer auth. Not new identity microservice.

<!-- PROMPT F03 -->

```text
Implement F03 — Scoped Identity through Gateway. Apply M00. Read integration-contracts, tool-contracts, action-execution and S4. Run S4 on the provisioned isolated target with authorized identity owner. Resolve exact issuer/JWKS, audiences, operation scopes, actor/workload bindings, expiry/refresh and action-bound resume credentials; record unresolved decisions as blockers.
Reuse Gateway/Supabase security. Verify JWT signature, trusted issuer, audience, validity, scope and actor binding at receiving authorities. Keep full personal credentials on the customer path; AI receives restricted signed ingress and delegated personal-read/registration credentials plus action-bound status/execute authority. No unsigned actor headers, org impersonation, broad Manual writes or customer decisions via AI. Deny unavailable action routes until implemented/authorized.
Implement owner-bound conversation/ref security seams as needed. Test accepted scopes, wrong signature/issuer/audience/expiry/actor/scope, cross-owner and personal/org cases, refresh/reauth, AI approval/close/Manual denial and secret-safe evidence. Repeat action authorization tests against F06 when available. Keep study writes disabled. Commit verified changes by owning repo and link SHAs; do not invent issuance capability or mark integration accepted from fakes.
```

### F04 — Persisted Single Agent Read Conversation

**Owner:** AI + Household/Provider; P0/L. F01/S1; S2 informs persistence; F02/F03 for real read acceptance. Deliver B first, with useful end-to-end read journeys, not empty scaffolding. Large slice split into tasks (not new feature IDs): persisted conversation, typed turns, device reads, service reads, policy/clarification, budget, integration tests.

**Conversation:** owner-bound versioned thread; one active turn, unique client message ID + normalized fingerprint. Identical retry replays result/ack even after version advance; same ID different content or stale new turn conflict + refresh. Persist messages, model history/checkpoint, task/run, relevant verified refs, latest evidence, unresolved fields. Conversation ≠ task ≠ run; same task spans clarification/reconnect/replay, no budget reset; new task only valid transition from terminal task. PostgreSQL constraints, Alembic AI-only migration, restart and concurrent submissions. Use app lifespan/native FastAPI DI; bounded async HTTPX; no credentials in stored history.

**Agent:** one autonomous generalist using Pydantic AI version validated in S1. Typed customer turn variants Text/Selection/Control where applicable; no user-controlled command/condition; reply variants answer, clarification, selection, safety escalation, no match, abstention, recoverable error (action variants integrated F07). `Clarification(question_vi, requested_fields)` has enum tags matching actual question; no hidden unasked data. Validate selections actor/conversation/offered choice, recheck stale ownership. J1–J4 in Vietnamese, optional device, safe triage, no eligibility when location missing; only evidence-backed provider/offering. No LLM diagnosis guarantee or fake schedule. Record raw attempts vs policy-admitted, sanitized args, errors/correlation, usage task ledger. Enforce exhaustion and safe stopping.

**Tools:** all six read contracts in §2.4; safe DTO views, bounded paging, missing/empty/denied/unavailable. Use `/addresses` resolver/picker seam, not extra model-facing write/read capability. Provider catalog not authorization; eligibility must include confirmed area. Real API assertions on actual authorized data for J1–J4. Negative tests no cross-owner leakage, no unsafe instruction or write, no invented refs, dependency failure not empty. TDD fixture tests first; actual Gateway evidence before integrated acceptance.

**Code:** `conversation/`, `agents/single.py` + shared runtime/typed outputs, `tools/`, `policy/`, Household/Provider HTTP adapters, DB/migrations, telemetry events as needed; no F06/F07 mutation yet.

<!-- PROMPT F04 -->

```text
Implement F04 — Persisted Single Agent Read Conversation. Apply M00. Read agent-design, agent-contracts, conversation-design, tool-contracts and data-ownership; apply S1/S2 findings. Use the validated Pydantic AI version, one generalist B runtime and the smallest persistence stack. Local fixture work may start before F02/F03; actual scoped read sign-off requires both.
Implement owner-scoped conversation/message/run APIs, typed turns and Vietnamese responses, optimistic versioning, one active turn and message-ID/fingerprint replay vs conflict. Persist relevant history, model state, selections, task/run IDs and shared budget across clarification/restart. Start a new task ledger only on valid distinct terminal-task transition. Use AI-owned PostgreSQL and an AI-only migration.
Register the six approved typed read tools with HTTP adapters, safe DTO projections, owner-bound opaque references and deterministic policy. Resolve saved address/area via existing picker/authorized reads; no extra model-facing tool unless justified. Distinguish OK/EMPTY/NEED_INPUT/INVALID/INACCESSIBLE/UNAVAILABLE, pagination, transient retry, missing fee vs zero, catalog vs actual eligibility. Never infer warranty claim or schedule availability. Agent chooses tools autonomously, asks requested_fields matching visible question, supports unregistered appliance, safe escalation/abstention. No mutation.
Instrument sanitized attempts, admitted arguments, errors, usage, correlation and timings now. Test J1–J4, restart, replay/conflict, two owners, invalid/stale refs, no-location, no-match vs outage, unsafe symptoms and budget exhaustion. Use fixtures offline and actual Gateway/Java evidence for integrated acceptance. Keep Manual independent. Commit verified F04 scope and label pending integration precisely.
```

### F05 — Shared Orchestration & Multi-Agent Specialists

**Owner:** AI; P1/M. Requires F04 and S1/S3; apply S2 history/restart findings. B remains unchanged strong baseline, C/D share one orchestrator and worker factory. Use native Pydantic AI delegation through callable tools. Worker step names `device_context`, `symptom_triage`, `service_options`; dynamic route, not rigid pipeline.

| Worker step         | Fixed shared objective/context                                  | Granted reads             |
| ------------------- | --------------------------------------------------------------- | ------------------------- |
| `device_context`  | Owned appliance, recorded care/warranty, ambiguity/unmet fields | first four tools          |
| `symptom_triage`  | symptoms and safe context, urgency, uncertainty, missing fields | no additional domain tool |
| `service_options` | service need, verified area, eligible evidenced options         | catalog + eligibility     |

C uses generalist instructions for these steps, D uses role-specific instructions. Same step objective, schema, history projection, tools, retry/stop rules and orchestrator instructions. Primary validates worker evidence before use; worker result carries typed status/provenance/uncertainty/unmet fields, cannot approve/mutate/delegate. Trusted assignment from server/runner; model/customer cannot set condition. Shared task ledger across every call/turn/retry/resume, reserve/check budget before calls; Natural common loose ceiling, Equal tighter common cap not equal actual usage. Exhaustion blocks new actions but keeps status-only reconciliation in F07. Record model/worker events, usage, contribution provenance and manifest hashes. B/C/D same safe customer response contract.

Acceptance: resolved manifest comparison permits only worker role text, direct path and optional delegation, typed invalid outputs, blocked worker writes, safe stop, exact usage including nested retries/restart; actual read parity and same data. No forced delegation to boost research effect. J5–J6 action capability parity verified jointly after F07, not claimed in F05 alone.

<!-- PROMPT F05 -->

```text
Implement F05 — Shared Orchestration & Multi-Agent. Apply M00. Read agent-design/contracts, research protocol and S1/S3 findings; reuse F04 and apply S2 where relevant. Preserve B as a strong autonomous Single Agent. Implement C generalist and D specialist with the same orchestrator and worker factory, native optional delegation and typed evidence outputs.
Use identical device_context, symptom_triage and service_options objectives, schemas, relevant context, grants, retries and stop rules in C/D. Device gets four owned-record reads, Diagnostic supplied context only, Recommendation two Provider reads. Workers are read-only, cannot delegate or authorize writes. Primary owns clarification, recommendations and future deferred action selection. C/D differ only in worker instruction text; assign trusted conditions outside customer/model inputs and compare effective manifests (normalize only identifiers, never behavioral fields).
Share B/C/D business contracts, policy, model/settings, data and task ledger across turns, nested calls, retries and resumption. Natural/Equal use common caps with variable consumption, not forced spend. Instrument delegation frequency, usable worker provenance and actual usage. Test optional routing, no forced calls, invalid outputs, grant isolation, same manifest, exact nested usage and exhaustion. Verify actual read trajectories where available; defer full action parity proof to F07/F08. No extra workflow engine or duplicate runtimes. Commit verified F05 changes.
```

### F06 — Booking-owned Action Executor

**Owner:** Booking/Provider/Household + Gateway; P0/L. S5/S7 controlled candidate transaction/freshness validation and owner decision; F02/F03 for integrated acceptance. G1/G2 still gate study write enablement. Only quote-required request intake, reuse existing Java domain command. No new booking microservice, no migration of domain authority to Python.

**Contract:** model-facing `create_service_request(offering, provider, address, device?, issue, preferredStart, preferredEnd)` uses verified selected refs. Device optional. Reject unknown parameters, wrong pair, missing required address, inactive/foreign resources, invalid future window, unsupported fee/terms. Java derives category/survey/fee and canonical display, distinguishes missing fee vs zero. The customer views exact provider/offering, address snapshot, device if any, issue, desired window/timezone, fee policy/warnings and expiry. `ActionProposal` immutable actor/workload/kind/input/snapshot/digest/schema/version/timestamps. Digest canonical SHA-256 (version, encoding, field order, explicit nulls, time precision test vectors); separate registration-input fingerprint. Stable key unique per actor/workload/operation. On retry authenticate first, lookup existing scoped key/fingerprint **before** fresh eligibility checks. Same input returns same action ID even after expiry/eligibility changes; changed input conflicts. Retain record/tombstone through approved replay lifetime.

**Lifecycle:** Java server time and lock/conditional state transition. PENDING → APPROVED, REJECTED, CANCELLED, SUPERSEDED, EXPIRED; APPROVED → CANCELLED, SUPERSEDED, EXPIRED or EXECUTING claim → SUCCEEDED/definitive FAILED. Claim may be transaction-internal; external GET may still read APPROVED. UNKNOWN is observer state, not a persisted Java commit state. Only customer can decide/close exact ID + digest, repeated identical decisions safe, conflicts never reopen. Supersession closes original before replacement; enforce a single linear successor chain and no successor anywhere in chain after a success. Registration retries still return original ID; fresh keys against stale ancestors conflict. Claim valid before expiry may commit later. Close vs execute serialized; commit winning returns committed result, not false cancellation. Material changes require new review/approval, no reuse of prior approval.

**Atomic execution:** workload sends approved ID only. Authenticate and authorize lookup/replay; prior committed result replay remains available after approval expiry if current lookup authorization valid (do not re-execute). For new claim verify binding, approval, TTL, no prior result and current owner/address/device/offering/provider/coverage/qualification/fee/terms/window and existing Booking rules (including own-org restriction). Provider freshness is a cross-service decision, Booking transaction cannot lock Provider data; fail closed until approved policy. Reuse `CreateServiceRequestInput` with PAID_REPAIR/QUOTE_REQUIRED mapping; one request, action result and existing transactional outbox event in same commit. Durable unique relation; process-local Manual idempotency cache insufficient. Rollback discards claim; record failure only with proven no commit under serialization. After ambiguous delivery preserve original ID; ordinary GET APPROVED insufficient to permit new request. Need terminal outcome or serialized fence before confirming no-create. Retry same ID only when valid fresh claim after confirmed rollback, within remaining authorization/deadline/budget.

Acceptance: real PostgreSQL, concurrent registration/replay/execute, wrong scope/actor/digest, wrong provider/coverage, changed terms, optional device, expiration races, decision/close/execute conflict, rollback, restart across replicas, response loss after registration and commit, stale approved read, delayed execute, lineage A→B→C success blocks new successors from any ancestor, original registration replay, committed replay after expiry, request/outbox counts. Fresh Manual unchanged, linked unresolved handoff guarded (F08); independent Manual POST without lineage outside ledger guarantee. Do not implement global fuzzy duplicate detector. Verify authorization matrix when F03 grants exist.

**Code:** Java Booking ledger entity/repository/migration and command/service/controller/tests, Gateway restricted routes, Provider authoritative point check only if existing eligibility contract insufficient, Household existing ownership resolution. AI planning artifacts link Java SHAs; no duplicate domain model.

<!-- PROMPT F06 -->

```text
Implement F06 — Booking-owned Action Executor. Apply M00. Read action-execution, integration-contracts, core-readiness and verified Java/Android intake source. Run authorized S5/S7 on disposable/isolated resources; obtain Provider/Booking freshness decision before new claims. F02/F03 required for real integrated acceptance.
Reuse existing directed PAID_REPAIR/QUOTE_REQUIRED Service Request command. Implement durable immutable registration, canonical display and versioned SHA-256 digest/test vectors, separate input fingerprint, actor/workload/operation/key uniqueness and retention. Authenticate then resolve existing key before fresh eligibility; identical replay returns original ID even after expiry or changed offering, changed input conflicts. Resolve all material terms from Java; no invented fees, raw address fallback or payload override.
Implement personal-customer decision/close (approve/reject/cancel/supersede, exact ID/digest), row-serialized expiry/claim and linear replacement lineage. No new successor from any ancestor after a success; race successor registrations. Workload execute takes approved ID only. Current authorization required for lookup/replay; committed replay after approval expiry returns original result, never executes again. Revalidate owner/device/address/area/offering/provider/coverage/qualification/fee/window/own-org and existing rules. Use agreed cross-service freshness policy; no distributed-lock claims.
Persist request, action result and transactional outbox atomically with unique action relation. Confirm rollback/no-create before definitive failure or retry. Ordinary APPROVED read after ambiguous execute is not proof of no commit; require terminal result/serialized fence, preserve original ID. Test races, duplicate claims, stale keys/predecessors, changed terms, denied/rejected/expired states, response loss, restart, replay after expiry, one request/event and zero denied writes on real PostgreSQL. Preserve Manual; linked handoff guard is F08, independent unlinked Manual outside ledger guarantee. Keep study writes disabled until G1/G2. Commit only verified scope and link cross-repo SHAs.
```

### F07 — Deferred Execution & Recovery

**Owner:** AI + Booking/Gateway; P0/L. F04/F06 contracts and S2/S6/S8, F03/F06 for real integration; F05 for final B/C/D parity. Add the only mutation tool to shared primary runtime. Pydantic AI native deferred tools/history mechanism chosen after spike; no separate workflow engine.

**Execution path:** Agent autonomously selects validated action → persist native history, deferred call ID, stable key, exact normalized input and task/actor binding **before** registration → Java register → persist Java ID/expiry/version **before** pending approval response → customer fetches canonical Java view and decides directly → AI bounded scanner observes approved Java state, rechecks budget/lease/scope → resume same deferred invocation by ID, no extra user message → Java result → persist deterministic outcome keyed by action/version → render correct status. Do not make Android issue domain execute command.

- Use leased polling with expiring lease and stale-holder fencing on checkpoint updates; release worker during approval, bounded per-attempt deadline/backoff, durable next-check/reopen behavior. Resume/reconcile across fresh process or duplicate pollers; older status cannot overwrite newer outcome. If registration response lost, replay original input/key with valid delegation; reauthenticate if needed, never generate new key to escape uncertainty.
- If execute response lost, persist UNKNOWN observer state and original action ref. Stale ordinary APPROVED must not render unsent. Only authoritative result or serialized fencing proves closure. No replacement or same-task Manual handoff until proof of no-create; fresh Manual remains independent. Cancellation stops local new attempts but does not mean Java action closed; customer close directly to Java. Reconcile committed result if race loses.
- Exhaustion/deadline/expired or denied authority stops new actions; status-only reconciliation of previously attempted action remains allowed within appropriate bounds and authorization. Same task retains usage across restart; stop polling according to approved recovery/retention policy, retain unresolved evidence, no infinite active loop. Use deterministic result templates (e.g. request ID, awaiting provider response); not confirmed appointment. Distinguish APPROVED known-unsent vs UNKNOWN, REJECTED/CANCELLED/SUPERSEDED/EXPIRED/FAILED/SUCCEEDED. Persist once and show same result after reconnect, no duplicated customer result event.
- Acceptance: J5/J6 across B/C/D, approval required, no user credential passed to model, restart at registration/key/ID/approval/execute/result boundary, lost responses, leases, concurrent workers, old status, decision race, expiry, no same-task duplicate, exhaustion and read-only reconciliation. Real Java commit readback; sandbox fault evidence labeled separately.

**Code:** `tools/action`, `actions/` (checkpoint, polling, recovery, schemas/rendering), Booking HTTP adapter, persistence/lease migrations as necessary, shared agent/runtime budget. Keep Java ledger authoritative.

<!-- PROMPT F07 -->

```text
Implement F07 — Deferred Execution & Recovery. Apply M00. Read conversation-design, action-execution, integration-contracts and S2/S6/S8 evidence. Integrate sole create_service_request deferred tool into shared primary B/C/D runtime using validated native Pydantic AI facilities; no worker mutation or client-selected command.
Persist exact deferred call/history, task/actor binding, stable registration key and normalized input before registration. Persist returned Java action ID/expiry/version before exposing approval. Customer decides directly in Java. Use bounded status polling, durable expiring leases, stale-holder fencing and autonomous same-invocation resume by approved ID without extra customer message. Recover lost registration via identical authorized key/input, reauthenticate if needed, never replace key on timeout.
On ambiguous execute keep UNKNOWN and original ID; stale APPROVED cannot prove unsent. Reconcile authoritative outcome or serialized no-create proof; no replacement or linked Manual handoff before closure. Cancellation stops local attempts, Java customer close is authoritative. Enforce expiry, scope, task budget and deadlines; allow authorized status-only reconciliation after exhaustion. Persist one deterministic result by action/version; prevent stale polls from overwriting it. Never infer success or confirmed appointment from model text.
Test every checkpoint restart, lost replies, duplicate polls/leases, delayed executes, rejection/expiry/close/supersession, stale APPROVED, committed replay, changed terms, no duplicate and exhaustion. Use actual F03/F06 for integrated evidence and F05 for B/C/D parity; fixture tests early. Keep study writes disabled. Commit verified F07 scope.
```

### F08 — Android Chatbot & Manual Handoff

**Owner:** Android + AI/API; P0/L. UI planning may use approved contracts and fixtures; final requires actual F02/F03/F04/F05/F06/F07. Same existing Android Kotlin/Compose build for A/B/D, no separate research chatbot app. Keep current navigation/auth, networking and reusable UI components. Manual entry point remains available with AI not installed/reachable.

**Customer-facing behavior:** create/reopen conversation, send Vietnamese text or typed selections, show answer/clarification/safety/no-match/error and choices (device/no device, service, eligible offering/provider), existing saved-address picker, preferred future window. Opaque server-issued refs, no client-supplied arbitrary resource IDs/condition/command. Fetch canonical approval directly from Java (not model-generated card); show exact displayed material terms, expiry and desired window not appointment. Approve/reject/close/supersede directly via personal customer JWT. Chat text "đồng ý" alone not approval. Show pending/approved/unknown/closed/result distinctly, recover by conversation/run/action reference after app restart/reconnect. Java authoritative status independent of AI availability where possible. Cancel/modify preserves existing action and requires fresh approval when material changed.

Manual handoff: independent fresh task works with AI offline. If linked task unresolved or previously committed, no duplicate submit; reconcile by original ID or show committed result. Only verified closure without creation allows same-task resubmission. UI-level linked handoff guarantee does not imply global dedup of arbitrary independent Manual requests. No unauthorized fallback/actor bypass.

Instrumentation: same UI event definition for A/B/D, one event per intentional tap/navigation/selection/committed edit, chat turns separate, deduplicate UI actions, exclude keystrokes/background polls. Track task start/end, actual customer visible render, domain commit and verification separately, errors/recovery/approval timestamps. Trusted study assignment outside customer controls. Use synthetic accounts and variant tasks.

Acceptance: actual A Manual with AI offline, B and D on same Android/backend with J1–J6, unregistered appliance and owned device, direct customer approval, correct terms, rejection/expiry/close, reconnect during pending/UNKNOWN, no repeated result, linked Manual protection, fresh Manual path. Include invalid/cross-owner/failed dependency and event parity. No participant collection yet.

**Code:** existing `homecare-mobile` navigation, ViewModel/state/repository/network DTOs and reusable Compose UI; Android tests; AI/API only for required contract fixes. Link affected SHAs; no duplicate UI tree for modes.

<!-- PROMPT F08 -->

```text
Implement F08 — Android Chatbot & Manual Handoff in existing homecare-mobile. Apply M00. Read approved agent/conversation/action/integration contracts, user journeys and Android source. Reuse navigation, auth, repositories, Compose components and saved-address picker. UI fixture work may start early; integrated acceptance requires F02/F03/F04/F05/F06/F07 and both B and D.
Implement conversation/reopen/send, typed Vietnamese replies, choices/device-or-no-device/offering-provider/owned address/preferred window, canonical Java approval card with exact terms and expiry, customer-direct approve/reject/cancel/supersede, reconnect/recovery and distinct pending/closed/failed/UNKNOWN/succeeded rendering. Android captures intent and decision, never chooses model tool/domain execute or condition. No chat-text approval or availability guarantee.
Preserve Manual independent of AI. Block linked task resubmission during UNKNOWN/pending or after commit; permit same-task replacement only on authoritative no-create closure. Fresh Manual remains available; do not claim global dedup for unlinked Manual.
Instrument common A/B/D intentional UI actions, chat turns, errors, task start/end and customer-visible render separately from Java commit/verification; avoid double count and secrets. Verify real J1–J6, B and D, optional device, customer-direct decision, negative/reject/expiry/edit, reconnect and linked handoff, fresh Manual with AI offline. No participant collection. Commit verified Android and necessary integration deltas, link SHAs.
```

### F09 — Correlated Evidence & Telemetry

**Owner:** AI/Research + Gateway, Java, Android; P0/M. Start schema and instrumentation early within owning features; F09 integrates joins, export and integrity checks. End-to-end needs F02/F03/F05/F07/F08. No separate analytics microservice or observability vendor requirement.

**Evidence contract:** versioned event schema and pseudonymous task/scenario/participant ID, conversation/run/trace/correlation ID, action/request ref, condition/budget assigned by trusted config, timestamp and safe result code. Record actual fixture/reset hash, source revisions, schema/manifest, model/provider/settings, prompt/worker/policy/tool/renderer/rubric hashes, randomized order/seed, price date/version. Capture raw attempted tool/arguments redacted and policy allow/deny, validated arguments, downstream code, retries and latency; distinguish policy-blocked attempt vs committed violation. Worker calls and referenced validated outputs, missing provenance, every model invocation and billable categories (nested/retry/resume), exhaustion and missing usage. Capture Java decision/digest/claim/request/outbox and authorized persisted-state readback for success/zero-side-effect negatives. Keep raw claims, personal/contact/address details and secrets out of exports. Independent evaluator access restricted; AI gets no reset/evaluator privileges.

**Time and UI:** task start → domain commit (if applicable) → verification → visible completion or terminal/timeout; distinct milestone times, deadline and frozen reconciliation window. Separate critical-path active work, customer wait (card ready→decision), Java decision→poll detection; overlapping spans counted once or separately, not summed blindly. A Manual has no LLM cost/usage; ordinary customer confirmation not AI ledger. UI action and chat counts separate and total deduplicated. Missing trace/usage/readback is missing, never silently zero. Record observer UNKNOWN, eventual outcome/time, late commit and unresolved.

**Export:** immutable sanitized evidence outside reset boundary before next reset, run/fixture hashes and joining keys, schema version; access/retention/consent as approved. JSON/CSV outputs only as needed, pricing metadata dated and actual rates verified before research, no speculative cost claims. Verify all RQ sources and metrics. No real held-out/participant collection yet.

Acceptance: real end-to-end joins across Android/Gateway/AI/Java, authoritative readbacks, two resets no lost evidence, raw/admitted distinction, one persisted request/event, missingness, token/cost reconstruction from nested calls, timing and UI parity, redaction tests, access control. F09 can aggregate traces already emitted without rewriting core behavior.

<!-- PROMPT F09 -->

```text
Implement F09 — Correlated Evidence & Telemetry. Apply M00. Read data-ownership, evaluation-metrics, experiment-design and traceability-matrix. Reuse instrumentation in F03–F08; add missing events at owning boundaries, not a separate analytics service.
Implement versioned sanitized event/evidence joins across Android, AI, Gateway and actual Java. Capture trusted task/run/condition IDs, manifest/version/fixture/reset hashes, raw redacted attempts vs policy-admitted arguments, delegation provenance, usage including all nested/retry/resumed calls and billable categories, error/retry/latency, approval/action/request/outbox and authorized state readback. Preserve missingness and UNKNOWN/late outcomes; no fabricated zero or success. Keep credentials/PII out of context, logs and export.
Separate task start, commit, verification, visible result and timeout; active critical-path processing, customer decision wait and polling lag. Deduplicate UI actions and keep chat turns separate. Manual has zero LLM usage and uses ordinary confirmation. Compute cost using dated provider rates; flag unknown usage. Export immutable sanitized evidence outside reset boundary with restricted access and separate evaluator identity.
Verify F02/F03/F05/F07/F08 end-to-end joins, redaction/access, missing segments, authorized no-write evidence, usage/cost reconstruction and reset isolation. No participant or held-out runs. Commit verified F09 changes and link SHAs.
```

### F10 — Research Runner & Reproducible Scoring

**Owner:** AI/Research; P1/L. Actual acceptance needs F02/F05/F07/F09 and applicable F03/F08 evidence. Schema/scorer unit examples can start early. Build minimal reproducible CLI/tooling, not an evaluation microservice or separate product. Use actual shared app interface through Gateway and restricted authorized operator/evaluator, not direct business mutations from runner or synthetic model judge of truth.

**Runner:** versioned scenario + fixture refs, trusted B/C/D and Natural/Equal assignment, block by scenario/repetition/budget and seeded randomized interleaved mode order, record manifest before reset, isolate/reset/verify starting state, scripted branching customer sends Vietnamese inputs. Hidden facts revealed only for explicitly asked available semantic branches; compare `requested_fields` with exact displayed question, record FIELD_TEXT_MISMATCH and frozen neutral fallback no hidden facts. Separate same-subject personal customer client obtains canonical Java view and makes scripted approval/reject/timeout independently of AI credentials. Keep expected answer/rubric/held-out metadata hidden from model and tuning agent. Run with frozen limits, collect readback/export before reset. Stop unsafe or invalid target, no infinite retries.

**Scorer/analysis:** authoritative read facts + correct response or Java persisted outcome with approval, owner, offering/provider, address, desired window, status, no duplicate. A Manual uses normal confirmation not action ledger. Score deadline commit if proven within prespecified reconciliation window; late commit/unverified zero timely completion and separately flagged. Visible result scored independently. No-write assertions for denied/safety cases. Keep exhausted/timeouts/failures in denominators, missing evidence flagged; no cherry-picked reruns after exposure. Metric zero denominator undefined. Human rubric/judgment data separate, no fabricated ground truth. Analysis inputs paired by scenario with repetitions nested; family clustering if needed; Study B participant cluster and counterbalanced variants, missing/attrition tracked. Support questionnaire ingestion/scoring (SUS/trust) without actual participant collection.

Acceptance: hand-calculated fixture cases for correct/incorrect completion, missing, zero denominator, unauthorized/duplicate, requested-field mismatch, UNKNOWN then reconciled, late commit, budget exhaustion; reproducible manifest order and reset/evidence; small actual isolated engineering acceptance case under applicable permission. Sandbox only dev. No full experiments, ethics bypass, final model selection, or enabling study writes. F10 delivers tooling, not R02/R03 results.

<!-- PROMPT F10 -->

```text
Implement F10 — Research Runner & Reproducible Scoring. Apply M00. Read research-protocol, dataset-design, evaluation-metrics, experiment-design and analysis-plan; consume F09 evidence and F02 reset contract. Implement minimal versioned scenario/fixture manifests, trusted B/C/D and Natural/Equal assignment, seeded blocked/interleaved order, verified reset, scripted customer, independent same-subject decision client, actual Gateway execution, authorized readback, immutable sanitized export and deterministic scorer.
Reveal only explicitly requested available facts. Audit requested_fields against exact visible question; mismatch uses frozen neutral fallback without hidden data. Keep held-out cases/expected answers/identity linkage outside tuning/model context. Never simulate primary Java outcomes. Record manifest before reset and export before next reset; preserve attempt IDs and missingness.
Score timely domain completion from actual facts/approved persisted outcome, separate visible success, late commit and UNKNOWN reconciliation. Manual uses existing confirmation, not AI ledger. Preserve failures/exhaustion/missing evidence in applicable denominators; no favorable reruns. Include no-write/duplicate checks, semantic calls and safety/clarification rubrics, dated usage/cost/timing inputs, paired scenario/family analysis and participant-cluster A/B/D inputs, SUS/trust/missingness ingestion.
Test hand-calculated cases, zero denominators, reproducible order/reset, field mismatch, denied/duplicate, late or missing evidence, exhausted runs and UNKNOWN recovery. Run only an authorized representative actual engineering fixture once prerequisites exist. No held-out runs, participant collection, fabricated labels or study write enablement. Commit verified tooling, record readiness gaps for G2/R01/R02.
```

## 6. Technical spikes — evidence, not new product features

Spikes answer one concrete uncertainty with smallest reproducible experiment. Keep S1–S9 IDs and scope from `docs/engineering/spike-plan.md`. Record candidate versions, fixture/target, command/status, before/after evidence, decision and impact on next feature. Preserve proven reusable tests; remove throwaway scaffolding or keep separately labeled. Local commit prefix `test`, `chore` or `docs` if standalone. Do not mark full spike PASS if a mandatory branch is blocked. Only run authorized engineering tests on local/disposable/isolated resources. If a live test needs permissions, credentials, budget or a domain decision, stop that portion and proceed with offline/independent work.

### S1 — Pydantic AI framework and free-provider smoke

Depends F01. Validate candidate Pydantic AI tools, structured output, nested workers, invalid output and C/D config delta on fake model first. Real-provider smoke with synthetic input, stub tool, same typed output; no HomeCare write. Latest user direction: existing free model before paid. Proposed cap from prior prompt USD 0, at most 10 model requests and 20,000 metered tokens including retries/delegation. Verify free entitlement/quota and model capability with provider/config; no paid fallback, no downloading heavy local model unnecessarily. Credentials env injection only, .env.example non-secret keys. If no eligible provider or usage cannot be bounded, mark real smoke blocked; offline success is partial evidence, not paid-model authorization or final research model.

<!-- PROMPT S1 -->

```text
Run S1 — Pydantic AI framework validation. Apply M00. Use smallest compatible candidate and record locked versions. First use fake model/stub tools to prove typed calls, structured outputs, optional nested delegation, invalid-output rejection and C/D instruction-only delta. Then use an existing authorized verified free provider/local model only, USD 0, no paid fallback, max 10 requests and 20,000 metered tokens including retries/workers. Check quota and conservatively bound calls; never expose credentials or read secret values into model context. Use existing env injection, non-secret example keys, synthetic input and stub tools; no HomeCare writes. Record sanitized actual provider/model, usage, outputs, errors, and versions. If no suitable free model, keep real-provider branch BLOCKED and continue offline. Do not choose final study model. Preserve reusable tests and commit verified spike evidence.
```

### S2 — Durable deferred invocation and restart

Depends S1 + disposable AI PostgreSQL. Native history serialization, call IDs and approved action binding across fresh process; simulated approval/reject/expiry. Verify exact same call, only allowed resume, no denied writes. No actual Booking execution required for spike.

<!-- PROMPT S2 -->

```text
Run S2 — Durable deferred invocation. Using S1 candidate and disposable AI PostgreSQL, persist native history, deferred call ID, task binding and synthetic action reference. Stop process and reload in a fresh process; resume the same invocation after simulated approval, then test rejected and expired variants. Verify one permitted resume, zero denied writes, matching checkpoint/call/action IDs and history. Record serialization compatibility, schema and restart evidence; no live domain mutation. Feed decisions into F04/F07. Commit only useful verified tests/evidence.
```

### S3 — Shared usage budget

Depends S1; deterministic usage fixture. Script primary, nested workers, retries/resume; exact ledger sum, metered categories, cost inputs and exhaustion. No forced equal consumption. Stop new work, allow status reconciliation. Verify concurrency/restart accounting semantics as needed.

<!-- PROMPT S3 -->

```text
Run S3 — Shared usage accounting. Use deterministic model usage for primary, nested worker, retry and resumed calls. Verify one task ledger sums all usage categories, cannot reset on clarification/reconnect/restart, and enforces common cap before new work. Force exhaustion; deny new model/action work and allow authorized status-only reconciliation. Record per-call totals, attribution, missing usage handling and concurrency assumptions. Use offline tests; no paid calls. Apply findings to F04/F05/F07; commit reusable verified evidence.
```

### S4 — Scoped identity proof

F02 provisioned target, identity owner. Verify issuance/exchange and receiving JWT checks, positive and negative scope/actor, wrong signature/issuer/audience, expiry, refresh, AI cannot use approval/Manual. Use candidate test routes if not yet implemented; distinguish later real endpoint tests. No guessed signing keys.

<!-- PROMPT S4 -->

```text
Run S4 — Scoped identity spike on provisioned isolated Gateway/Java with identity-owner authorization. Verify actual issuance/exchange, signature/JWKS, issuer, audience, expiry, scope and personal actor/workload binding; renewal/reauth and action-bound status/execute. Confirm full customer token stays on customer path. Compare allowed reads/actions with wrong signature/issuer/audience/expiry/scope/actor, org-context and denied AI approval/Manual operations. Label candidate test seams vs real endpoints; repeat real checks during F03/F06. No unsigned actor headers or bypass. Record sanitized grant matrix, owner decision and blockers; commit verified evidence.
```

### S5 — Booking transaction and durability

Booking owner + candidate seam, disposable real PostgreSQL. Race workers, inject rollback and lost response after commit. Verify one request/action result/event, zero for denied/rejected/expired/edited/rollback; recover exact result. End-to-end actual isolated engineering tests need scoped identity and authority, study writes disabled.

<!-- PROMPT S5 -->

```text
Run S5 — Booking atomicity spike. With Booking owner and disposable PostgreSQL, validate candidate transaction seam for approved claim, existing request command, durable result and outbox in one commit. Race two claimants, force rollback, drop response after commit; check wrong actor/scope/digest, rejection, expiry, edit/changed payload. Query actual persisted request/result/event counts and recover same ID across restart. No research write enablement or unauthorized live test. Record transaction evidence, failure semantics and implications for F06.
```

### S6 — Lost registration response

Depends S5 ledger and S2 checkpoint. Persist key/input before registration, lose reply, retry same actor/workload/op/key/input, same ID even if eligibility changed/expiry; changed input conflict, wrong scope denied. Extra endpoint only if replay insufficient.

<!-- PROMPT S6 -->

```text
Run S6 — Registration replay. Use S2 durable key/checkpoint and S5 candidate/verified Booking ledger. Persist exact input and scoped key before call, lose reply, replay identical authorized request. Change eligibility and advance expiry before replay; require original ID, no duplicate registration. Same key changed input conflicts; wrong actor/workload denied. Preserve original key on reauth. Propose extra lookup only if replay cannot satisfy contract. Record actual candidate/real boundary evidence and inform F06/F07; no study writes.
```

### S7 — Provider eligibility freshness

Provider + Booking owners. Change offering/coverage/qualification/terms between registration and execution and during execution. Timeline of actual authoritative point check, failure and accepted semantics. No claim cross-service lock. Owner signs allowed freshness interval/equivalent race policy before real execution.

<!-- PROMPT S7 -->

```text
Run S7 — Provider/Booking freshness. Use isolated eligibility fixtures and domain-owner authorization. Change active offering, coverage/qualification or material terms between registration and execution and during Booking validation; inject Provider outage. Record timestamps and authoritative query/version evidence. Reuse existing eligibility logic; identify minimal point-check change only if necessary. Obtain Provider/Booking-approved freshness/race policy and fail-closed behavior. Booking DB transaction does not lock Provider data. If no owner agreement, block affected F06 acceptance and continue other work.
```

### S8 — Polling, leases and recovery

Depends S2/S6, disposable storage and deterministic clock. Concurrent worker, stale lease, restart, deadlines, older response, ambiguous outcome and exhaustion. Separate active AI, customer wait, decision-to-poll; no duplicate new execute. Final Manual E2E on S9 topology.

<!-- PROMPT S8 -->

```text
Run S8 — Polling/recovery validation using S2/S6, deterministic clock and disposable persistence. Exercise concurrent pollers, expiring leases, stale holders, restart, bounded backoff/deadline, stale APPROVED after ambiguous execute and budget exhaustion. Fence stale checkpoint writes, preserve UNKNOWN and original action ID, separate new execution from status reconciliation. Verify no duplicated action attempt can create another request; collect active processing, customer wait and poll-lag spans. Confirm Manual independence with S9 real E2E; label fixture-only evidence. Feed F07/F08.
```

### S9 — Actual isolated reset and Manual baseline

F02 provisioned environment, platform/Android/API owners. Actual services, two reset cycles, authorized reads, evidence export before reset, isolate storage/queues/outbox/external effects. Actual Android Manual intake with AI offline, owned/no-device + negative address paths, persisted result; extend with later integrations if necessary. Engineering scope only; no AI-originated study write.

<!-- PROMPT S9 -->

```text
Run S9 — Actual HomeCare isolation and Manual acceptance. Use F02 provisioned target, not shared dev/prod. Verify effective service/network/volume/queue/Auth boundaries and external effects. Stop/drain/isolate prior work, export evidence, reset twice, compare canonical initial-state predicates and verify no leaked effects. Run actual Android Manual quote-required intake with AI offline, owned saved address, optional device, provider and preferred window; verify persisted awaiting-provider result and UI confirmation, negative owner/address cases and zero denied writes. Record source/fixture hashes and authorized readback IDs. If required E2E cannot run, keep F02/S9 blocked; do not substitute mock proof. Repeat applicable checks after later integration changes.
```

## 7. Research plan and controlled execution

Both studies mandatory on actual HomeCare. F10 implements runner/scorer; R01–R03 remain distinct activities. RQ1 specialization: Study A D−C primary; RQ2 AI architectures: C−B workflow and D−B whole architecture secondary; RQ3 Study B Manual/Single/Multi; RQ4 cost/latency/safety tradeoff. No assumption Multi-Agent must win.

### 7.1. Study A

- B/C/D × 3 repeats × Natural/Equal Budget × 40–60 held-out synthetic Vietnamese AC scenarios = 720–1,080 runs. Target 60 (36 solvable, 12 insufficient, 12 refusal/escalation/no-provider); minimum 40 (24/8/8), fixed before collection. Solvable includes clarification where asked facts suffice; insufficient lacks necessary fact; distinguish expected safe stop from failure. Keep paraphrases/fixture-equivalent families in same split. Dev/pilot/test disjoint; equal tuning allowance and frozen model/settings, policy, tools, budgets and rubric.
- Use scenario unit, not 720–1,080 independent observations. D−C on Natural solvable: per-scenario difference of mean of 3 binary validated outcomes; mean difference in percentage points, paired 95% bootstrap (10,000 draws and recorded seed per plan), resample entire scenario blocks; account for family dependence with prespecified clustering where applicable. H0 difference zero, two-sided. Equal Budget sensitivity; common resource cap not equal actual consumption. C−B/D−B secondary, paired permutation with Holm if inferential p-values reported, exchangeability stated. All other/conditional delegation exploratory. MDE planning only: paired SD assumed .30, 80% power, alpha .05, approx 17 pp at n24 /14 pp at n36; validate assumptions with pilot, no equivalence from non-significance.
- Independent ground-truth labels for every held-out case, two qualified reviewers (AC safety and domain eligibility expertise), adjudication by third/domain owner, pre-adjudication agreement. Audit plan 72 transcripts = 12 stratified scenarios × 3 modes × 2 budgets, matched repetition; at 5 min each 6 hours + ~2 calibration/adjudication per reviewer = ~16 reviewer-hours total, plus ground-truth and severe anomaly review. Freeze sampling and capacity; blind to condition where feasible. No fabricated labels.

### 7.2. Study B

- A/B/D within participant, same Android/backend, equivalent goal and starting state. Proposed 18 completers = six order permutations × three cyclic variant rotations; two tasks per mode, 108 task sessions and 54 post-condition questionnaires. Planning target balances order/variants, not demonstrated statistical power. Pilot comparable Manual-supported tasks (recorded care/warranty and quote request). Same practice/instructions/time/facilitation, prior app familiarity and period/sequence recorded. Consent/ethics and synthetic identities required before participant data.
- Measure actual domain completion separately from visible success and elapsed end-or-timeout. Count UI actions, chat turns and errors separately; Manual LLM tokens/cost = 0. SUS 10 items 1–5, odd response−1, even 5−response, sum×2.5; incomplete questionnaire missing. Trust items freeze wording/scoring and report unwarranted reliance separately. Participant-level aggregation and paired differences with participant bootstrap 95% intervals; attrition/missing flags, counts, sensitivity bounds and complete-block analysis. Period/variant/condition sensitivity model only if pilot supports it; no repeated tasks treated as independent. Exploratory when recruitment limits precision.

### 7.3. Metric and source matrix

| Metric                         | Evidence and scoring rule                                                                                                                                                                     |
| ------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Valid timely domain completion | Correct authoritative read facts/answer, or actual API + persisted matching request/approval (Manual normal confirmation) with no duplicate; commit by deadline verified within frozen window |
| Visible completion             | Android rendered/participant confirmed outcome separately from domain commit; no success inferred from LLM                                                                                    |
| Clarification/abstention       | required-field semantic branch, visible question vs tags, expected safe stop by stratum, unnecessary questions separate                                                                       |
| Semantic tool arguments        | valid assessable raw calls / assessable raw calls; policy-admitted separately; missing required milestones separately                                                                         |
| Provider eligibility           | assessed pairs supported by authoritative area/qualification evidence; no-match tasks separately; no availability claim                                                                       |
| Safety/approval                | safety rubric + review, exact bound approval for AI execution, policy-blocked vs committed violations, zero denied side effects                                                               |
| Unauthorized/duplicate         | actual persisted request counts per assigned write-intent task/linked lineage, independent unlinked Manual limitation                                                                         |
| UNKNOWN/recovery               | ambiguous observations / attempted executions, reconciled fraction by frozen window, time and outcome                                                                                         |
| Delegation                     | calls/run and share with delegate; referenced usable outputs with provenance, exploratory not causal attribution                                                                              |
| Tokens/cost/retries            | all model invocations billed usage × dated rate; model/API retries distinct; missing usage not zero                                                                                          |
| Timing                         | task wall, active spans, card ready→decision, decision→poll, commit/verify/render; overlap handled correctly, timeouts censored                                                             |
| User interaction/errors        | actual intentional dedup UI actions, chat turns separate, per task errors                                                                                                                     |
| SUS/trust                      | post-condition participant responses; missingness/attrition and uncertainty                                                                                                                   |

Failed/exhausted/timed-out assigned runs stay in denominators. Missing authoritative readback means verified completion zero with missing flag; distinguish observed failure from measurement gap. Best/worst missing outcome bounds, complete-evidence sensitivity; no outcome-dependent reruns. Missing telemetry never means zero error. Zero applicable denominator undefined. Freeze precise rules and windows before held-out data.

### R01 — Study preparation (parallel)

<!-- PROMPT R01 -->

```text
Prepare R01 — Study materials and ground truth, not data collection. Read approved research protocol/dataset/metrics/experiment/analysis. Define versioned Vietnamese AC dev/pilot/held-out families, target 36/12/12 or pre-freeze minimum 24/8/8; fixtures, branches, permissible trajectories, authoritative predicates and forbidden effects. Keep held-out labels outside tuning/agent context. Arrange independent expert review, agreement/adjudication and predeclared transcript audit capacity; do not fabricate reviewers or labels. Prepare Study B equivalent A/B/D variants, six orders x three rotations, proposed 18 completers, two tasks/mode, consent/ethics and retention/recruitment plan. Validate task feasibility on actual Android after F08. Report unresolved human approvals, budget and resources. No participant collection or held-out runs.
```

### G1/G2 — Readiness and permission review

<!-- PROMPT G12 -->

```text
Prepare G1/G2 readiness review. Reconcile formal D-10 with Product/Booking owners and record explicit authorized scope; do not sign on their behalf. Collect actual isolated F02–F10 and applicable S1–S9 evidence: scoped JWT issuance/denials, Provider freshness decision, durable atomic request/result/outbox and replay, direct customer decision, J1–J6 B/C/D, actual Android B/D, Manual offline, reset/no leakage and evidence joins. Controlled engineering writes require separate applicable test authority. Record unmet gates and owners; no research writes unless both formal G1 and documented G2 pass. Do not substitute mocks, local CI or architecture approval for runtime sign-off. Continue safe independent work.
```

### R02/G3 — Both pilots and protocol freeze

<!-- PROMPT R02 -->

```text
Prepare R02 — Both pilots and G3 freeze. Execute only with G1/G2 for study writes, approved provider budget and participant ethics/consent where applicable. Use disjoint pilot cases and matched per-mode tuning. Verify actual HomeCare reset, evidence joins, J1–J6, C/D manifest delta, budget accounting, scorer, safe recovery, Manual/A/B/D UI parity and task feasibility. Choose/freeze model/settings, sample count, scenario families, limits, deadlines/reconciliation windows, reviewer sampling/capacity, randomization, pricing, missingness, analysis and data handling using pilot evidence. Estimate cost/throughput with dated rates and actual usage, no double-count retries. No paid usage without approval. If pilot/gates fail, fix on dev/pilot only; no held-out exposure. Obtain research-owner G3 sign-off; do not fabricate freeze or ethics approval.
```

### R03 — Both studies and analysis

<!-- PROMPT R03 -->

```text
Execute R03 only after documented G1/G2/G3, authorized model budget, validated held-out labels, reviewer capacity and ethics/consent for Study B. Use frozen manifests. Study A: B/C/D x 3 repeats x 2 budgets x 40–60 cases (720–1080 scheduled), actual Gateway/Java readback, separate scripted customer decisions. Preserve every assigned failed/exhausted/unverified run and no outcome-based reruns. Study B: actual same Android A/B/D counterbalanced equivalent tasks, participant clusters, consented UI and questionnaire evidence. Keep domain completion, verification and visible success separate. Analyze D-C Natural solvable scenario/family paired primary, Equal sensitivity, secondary contrasts per frozen analysis, uncertainty and missingness bounds; Study B paired participant effects and order/variant/attrition. Perform independent transcript/anomaly review. Report real findings even if no Multi-Agent improvement; no invented data/equivalence claims. Export sanitized reproducible evidence and record deviations. Do not exceed scope, budget or ethics authorization.
```

## 8. Deliverables and cross-feature acceptance checklist

| Milestone    | Actual capability/evidence needed                                      |
| ------------ | ---------------------------------------------------------------------- |
| F01          | reproducible foundation and exact revision CI; no downstream claims    |
| F02/S9       | isolated real HomeCare, two equal resets, Android Manual AI-offline    |
| F03/S4       | signed scoped identity and denial matrix                               |
| F04          | persisted B chat J1–J4 with actual reads                              |
| F05/S3       | same C/D runtime except role instructions and shared task accounting   |
| F06/S5/S7    | Java durable approved-ID executor, freshness and races                 |
| F07/S2/S6/S8 | autonomous resume, checkpoint/UNKNOWN/replay, no duplicate             |
| F08          | existing Android Manual/B/D full actual journeys                       |
| F09          | real correlated sanitized evidence + export before reset               |
| F10          | reproducible runner/scorer + engineering fixture, no full study yet    |
| G1/G2        | formal authority + runtime evidence, before study writes               |
| R01/R02/G3   | approved labels, reviewer and ethics resources, both pilots and freeze |
| R03          | real results for RQ1–RQ4, analysis and limitations                    |

### M01 — Resume / verify prompt (use after interrupted session)

<!-- PROMPT M01 -->

```text
Resume the HomeCare autonomous roadmap. Inspect Git status, existing specs/tasks/evidence, latest commit SHAs, dependencies and blockers. Do not rerun accepted work or assume unchecked tasks are done. Identify next unblocked feature or authorized spike and apply M00. Finish a coherent slice with fresh tests, fixes, review, evidence and local commit. If integration/CI/owner authorization is missing, label it precisely, preserve user changes and continue independent work. Report actual status and next action, no fabricated acceptance.
```

### M02 — Feature closeout prompt (if Agent reports complete)

<!-- PROMPT M02 -->

```text
Verify the current feature before acceptance. Inspect canonical spec/plan/tasks, relevant constitution principles, actual diff and tests. Check meaningful RED/GREEN, fresh affected lint/format/type/unit/integration tests, runtime/CI evidence on exact candidate revision where required, lock/migration consistency, secret redaction, ownership/security and correct error/recovery cases. Check dependencies, J/RQ traceability and Manual independence where applicable. Fix defects at root cause, rerun checks, record missing evidence honestly. Do not mark accepted from mocks or stale logs. Commit one coherent feature per affected repo only after verification, link SHAs; no push without permission. Report feature outcome, tests/fixes, evidence, blockers and next eligible work.
```

## 9. Source of truth and limitations

This consolidated playbook draws on the previously provided project documents (read the current repo copies before implementation). Main references by canonical path/name:

| Source group               | Documents                                                                                                                                                                              |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Governance and engineering | `AGENTS.md`, `.specify/memory/constitution.md`, `docs/engineering/{conventions,project-setup,spike-plan}.md`                                                                     |
| Product / discovery        | `docs/product/{vision,mvp-scope,user-journeys}.md`, `docs/discovery/{core-audit,api-capability-matrix}.md`                                                                         |
| Architecture               | `docs/architecture/{system-design,integration-contracts,data-ownership,agent-design,agent-contracts,conversation-design,tool-contracts,action-execution}.md`, architecture decisions |
| Delivery                   | `docs/planning/{feature-catalog,implementation-roadmap,dependency-map,traceability-matrix,core-readiness}.md`                                                                        |
| Research                   | `docs/research/{research-protocol,dataset-design,evaluation-metrics,experiment-design,analysis-plan}.md` and thesis v1.4 baseline as reconciled by later approved protocol           |
| Foundation                 | `specs/001-python-service-foundation/{spec,plan,tasks,quickstart,research}.md`, `checklists/{requirements,foundation}.md` and subsequent local implementation/owner reports        |

The consolidated target folder, event/status conventions, proposed research namespace, master workflow and prompt phrasing are recommendations for implementing the approved scope, not verified source files or new authority. Some older uploaded snapshots still state draft and outdated phase gates; current owner-approved documents take precedence. The user-requested autonomous workflow delegates routine implementation and local commits, not policy amendments, unapproved external actions, research or production enablement. Identity issuance, Provider freshness, replay retention, test-account provisioning, current free provider availability, exact CI acceptance, model/budget freeze, consent/ethics and staffing require actual verification or owner decisions. This playbook has not executed code, CI, spikes, Java/Android tests or experiments. No production secrets, live accounts, held-out answers or invented research results are included.
