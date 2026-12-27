# Hướng dẫn triển khai độc lập `homecare-ai-agent` trên Azure

Tài liệu kỹ thuật triển khai và vận hành **HomeCare AI Agent** (`ai-migrate`, `ai-api`, `ai-worker`) trên Azure VM dùng chung với `homecare-api`.

> Hạ tầng Azure dùng chung (Bicep, VM `vm-homecare-dev` tại `eastasia`, Key Vault, Caddy HTTPS, shared Docker network `homecare-network`) do `homecare-api` quản lý — xem chi tiết tại `homecare-api/deploy/azure/README.md`.

---

## Mục lục nhanh

- [Tiếp tục triển khai khi hạ tầng Azure đã tồn tại](#tiếp-tục-triển-khai-khi-hạ-tầng-azure-đã-tồn-tại)
- [1. Kiến trúc & Điều kiện hạ tầng](#1-kiến-trúc--điều-kiện-hạ-tầng)
- [2. GitHub Environment & OIDC cho AI Agent](#2-github-environment--oidc-cho-ai-agent)
- [3. Bootstrap AI Deployment](#3-bootstrap-ai-deployment)
- [4. Cấu hình đầy đủ `deploy/azure/.env`](#4-cấu-hình-đầy-đủ-deployazureenv)
- [5. Đồng bộ Secret (`sync-env.ps1`)](#5-đồng-bộ-secret-sync-envps1)
- [6. Kiểm tra Preflight](#6-kiểm-tra-preflight)
- [7. Build & Publish Image lên GHCR lần đầu](#7-build--publish-image-lên-ghcr-lần-đầu)
- [8. Migration cơ sở dữ liệu bằng Alembic (`ai-migrate`)](#8-migration-cơ-sở-dữ-liệu-bằng-alembic-ai-migrate)
- [9. Triển khai `ai-api` và `ai-worker`](#9-triển-khai-ai-api-và-ai-worker)
- [10. Xác minh Health Check & Readiness](#10-xác-minh-health-check--readiness)
- [11. Tích hợp với Backend (`homecare-api`)](#11-tích-hợp-với-backend-homecare-api)
- [12. Triển khai các bản phát hành tiếp theo](#12-triển-khai-các-bản-phát-hành-tiếp-theo)
- [13. Rollback thủ công](#13-rollback-thủ-công)
- [14. Xử lý sự cố & Khôi phục](#14-xử-lý-sự-cố--khôi-phục)

---

## Tiếp tục triển khai khi hạ tầng Azure đã tồn tại

> **Áp dụng cho trạng thái hiện tại:** Hạ tầng Azure (`vm-homecare-dev` tại `eastasia`, Key Vault, Docker, `homecare-network`), `id-homecare-ai-deploy-dev`, RBAC và `AZURE_ENV_FILE` của `homecare-ai-agent` đã sẵn sàng. **Đảm bảo `homecare-api` đã triển khai xong trước bước 4.**

1. Xác nhận `preflight.ps1` (từ repo `homecare-api`) đạt ở phần `homecare-ai-agent`:
   ```powershell
   powershell -ExecutionPolicy Bypass -File ..\homecare-api\deploy\azure\preflight.ps1 -Location eastasia
   ```
2. Xác nhận VM đang chạy & `homecare-network` sẵn sàng:
   ```powershell
   az vm show --resource-group rg-homecare-dev --name vm-homecare-dev --show-details --query powerState -o tsv
   ```
3. Xác nhận `deploy/azure/.env` hợp lệ (chỉ chạy `sync-env.ps1` nếu vừa thay đổi giá trị):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\deploy\azure\sync-env.ps1 -WhatIf
   ```
4. Kiểm tra CI trên PR #11 của `homecare-ai-agent`:
   ```powershell
   gh pr checks 11 --repo Tanh1603/homecare-ai-agent
   ```
5. Merge PR #11 vào `main` sau khi review (sau khi `homecare-api` PR #46 đã deploy thành công).
6. Theo dõi chuỗi tự động `CI` → `Publish AI Image (GHCR)` → `Deploy AI Agent to Azure DEV` (tự chạy `ai-migrate` rồi khởi động `ai-api` và `ai-worker`):
   ```powershell
   gh run list --repo Tanh1603/homecare-ai-agent --limit 5
   gh run watch --repo Tanh1603/homecare-ai-agent
   ```
7. Xác minh 2 container runtime AI (`homecare-ai-api`, `homecare-ai-worker`), readiness `/ready` và kết nối 2 chiều với API Gateway (xem [Mục 10](#10-xác-minh-health-check--readiness) & [Mục 11](#11-tích-hợp-với-backend-homecare-api)).
8. Sau khi kiểm thử tích hợp xong, deallocate VM từ phía quản trị Azure (`az vm deallocate --resource-group rg-homecare-dev --name vm-homecare-dev`).

---

## 1. Kiến trúc & Điều kiện hạ tầng

```mermaid
flowchart LR
    GW["api-gateway :8080\n(homecare-api-azure)"] <-->|"homecare-network\nhttp://ai-api:8000 ↔ http://gateway:8080"| AIAPI["homecare-ai-api :8000\n(768 MB)"]
    AIMIG["homecare-ai-migrate\n(one-shot Alembic)"] -.->|"alembic upgrade head"| NEON[("Neon PostgreSQL\nhomecare_ai")]
    AIAPI --> NEON
    AIW["homecare-ai-worker\n(1024 MB)"] --> NEON
    AIAPI --> AIVEN[("Aiven Redis TLS")]
    AIW --> AIVEN
    AIAPI --> RMQ["CloudAMQP AMQPS"]
    AIW --> RMQ
    AIAPI --> LLM["External LLM Provider"]
    AIW --> LLM
```

- **Không mở bất kỳ port public nào** cho AI Agent (`ai-api` chỉ `expose: 8000` trên mạng nội bộ `homecare-network`).
- **Tự động bật cờ bảo mật remote trong `compose.azure.yml`:** `AI_ALLOW_REMOTE_DATABASE="true"`, `AI_ALLOW_REMOTE_HTTP="true"`, `LLM_ALLOW_REMOTE="true"` (cho phép kết nối Neon, Gateway nội bộ HTTP và LLM cloud trong chế độ `APP_ENV=production`).

---

## 2. GitHub Environment & OIDC cho AI Agent

Repository `Tanh1603/homecare-ai-agent` sử dụng GitHub Environment `azure-dev` độc lập (giới hạn nhánh `main`), Managed Identity riêng (`id-homecare-ai-deploy-dev`), và biến/secret riêng:
- **Variables:** `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_RESOURCE_GROUP`, `AZURE_VM_NAME`, `AZURE_LOCATION`, `AZURE_KEY_VAULT_NAME`.
- **Secret:** `AZURE_ENV_FILE` (đẩy sang Key Vault secret `homecare-ai-env`).

---

## 3. Bootstrap AI Deployment

Chạy từ thư mục `homecare-api/` (trước khi tạo VM và **bắt buộc chạy lại 1 lần sau khi VM + Key Vault đã tạo**):

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\azure\bootstrap.ps1 `
  -RoleScope ai-deploy `
  -ResourceGroup rg-homecare-dev `
  -Location eastasia `
  -VmName vm-homecare-dev `
  -IdentityName id-homecare-ai-deploy-dev `
  -GitHubRepo homecare-ai-agent `
  -AllowedBranch main
```

---

## 4. Cấu hình đầy đủ `deploy/azure/.env`

Tạo file `.env` cục bộ từ mẫu (không ghi đè file sẵn có; bị loại trừ trong `.gitignore`):

```powershell
if (-not (Test-Path .\deploy\azure\.env)) {
  Copy-Item .\deploy\azure\.env.example .\deploy\azure\.env
}
```

### Bảng tham chiếu toàn bộ 27 biến trong `deploy/azure/.env.example`

| Nhóm | Biến | Bắt buộc | Mô tả & định dạng hợp lệ |
|---|---|---|---|
| **GHCR** | `GHCR_OWNER` | Có | Chủ repo GitHub chữ thường (`tanh1603`) |
| | `AI_IMAGE_TAG` | Có | Tag bất biến `sha-<12>` (workflow tự truyền ghi đè khi deploy) |
| | `GHCR_USERNAME` | Có (private) | Tên tài khoản GitHub dùng để `docker login ghcr.io` |
| | `GHCR_READ_TOKEN` | Có (private) | GitHub **Classic PAT** chỉ có scope `read:packages` |
| **Ứng dụng** | `APP_ENV` | Có | Đặt `production` trên Azure (bắt buộc PostgreSQL và `AI_GATEWAY_SECRET`) |
| | `LOG_LEVEL` | Tùy chọn | `INFO` (hoặc `WARNING` / `DEBUG`) |
| **Neon PostgreSQL** | `AI_DATABASE_URL` | Có | Bắt buộc driver `postgresql+psycopg://` (không dùng `sqlite`), endpoint direct Neon kèm `?sslmode=require` (an toàn với `&channel_binding=require`) |
| | `AI_MIGRATION_DATABASE_URL` | Tùy chọn | Role migration riêng trên **cùng host/port/database**; nếu để trống, `Settings.migration_database_url` tự fallback về `AI_DATABASE_URL` |
| | `AI_DB_POOL_SIZE` | Khuyến nghị | `3` (giảm số kết nối mở tới Neon DEV) |
| | `AI_DB_MAX_OVERFLOW` | Khuyến nghị | `2` |
| **Redis & RabbitMQ** | `AI_REDIS_URL` | Có | Aiven Redis/Valkey TLS: `rediss://default:<password>@<host>:<port>/0` |
| | `AI_RABBITMQ_URL` | Có | CloudAMQP AMQPS kèm vhost: `amqps://<user>:<password>@<host>/<vhost>` |
| **JWT & Gateway** | `AI_JWT_ISSUER` | Có | `https://<project-ref>.supabase.co/auth/v1` |
| | `AI_JWT_AUDIENCE` | Có | `authenticated` |
| | `AI_JWKS_URL` | Có | `https://<project-ref>.supabase.co/auth/v1/.well-known/jwks.json` |
| | `AI_GATEWAY_URL` | Có | `http://gateway:8080` (Docker internal DNS trên `homecare-network`) |
| | `AI_GATEWAY_SECRET` | Có | Bí mật nội bộ, **bắt buộc khớp `INTERNAL_GATEWAY_SECRET` của `homecare-api`** |
| **LLM Provider** | `LLM_PROVIDER` | Có | `openai-compatible` (không chạy Ollama cục bộ trên VM) |
| | `LLM_MODEL` | Có | Ví dụ `gemini-3.1-flash-lite` |
| | `LLM_BASE_URL` | Có | Endpoint OpenAI-compatible (ví dụ `https://generativelanguage.googleapis.com/v1beta/openai/`) |
| | `LLM_API_KEY` | Có | API key từ nhà cung cấp LLM (Google AI Studio / OpenAI-compatible) |
| | `LLM_TIMEOUT_SECONDS` | Tùy chọn | `180` |
| | `LLM_RETRIES` | Tùy chọn | `2` |
| **Agent Budget** | `AGENT_REQUEST_LIMIT` | Tùy chọn | `15` (số lần gọi model tối đa mỗi lượt) |
| | `AGENT_TOTAL_TOKEN_LIMIT` | Tùy chọn | `20000` |
| | `AGENT_TOOL_CALL_LIMIT` | Tùy chọn | `20` |
| | `AGENT_RUN_TIMEOUT_SECONDS` | Tùy chọn | `300` (khớp timeout SSE 300s của Caddy) |
| **Web Search** | `WEB_SEARCH_ENABLED` | Tùy chọn | `false` (mặc định tắt; đặt `true` khi bật tra cứu tài liệu kỹ thuật) |
| | `WEB_SEARCH_PROVIDER` | Tùy chọn | `duckduckgo` (mặc định), `tavily`, `brave`, hoặc `serper` |
| | `WEB_SEARCH_API_KEY` | Tùy chọn | Bắt buộc nếu dùng `tavily`/`brave`/`serper`; thiếu key sẽ fallback an toàn |
| | `WEB_SEARCH_MAX_RESULTS` | Tùy chọn | `5` (1..10) |
| | `WEB_SEARCH_TIMEOUT_SECONDS` | Tùy chọn | `8.0` (≤ 30s) |

---

## 5. Đồng bộ Secret (`sync-env.ps1`)

```powershell
# Kiểm tra Compose bằng .env cục bộ (không in secret)
docker compose --env-file .\deploy\azure\.env -f .\deploy\azure\compose.azure.yml config -q

# Xác thực đủ biến bắt buộc & nạp lên GitHub Environment Secret AZURE_ENV_FILE
powershell -ExecutionPolicy Bypass -File .\deploy\azure\sync-env.ps1 -WhatIf
powershell -ExecutionPolicy Bypass -File .\deploy\azure\sync-env.ps1
```

Luồng giao nhận khi deploy: `AZURE_ENV_FILE` → GitHub Actions (`az keyvault secret set --file`, không truyền qua Run Command args) → Key Vault (`homecare-ai-env`) → VM Managed Identity → `deploy.sh` kiểm tra hợp lệ và ghi nguyên tử (`chmod 600`) vào `/opt/homecare/ai-agent/.env`.

---

## 6. Kiểm tra Preflight

Chạy từ thư mục `homecare-api/`:

```powershell
powershell -ExecutionPolicy Bypass -File ..\homecare-api\deploy\azure\preflight.ps1 -Location eastasia
```

---

## 7. Build & Publish Image lên GHCR lần đầu

Workflow **`Publish AI Image (GHCR)`** (`.github/workflows/publish-image.yml`) tự động chạy sau khi `CI` pass trên `main`, build `ghcr.io/<owner>/homecare-ai-agent:sha-<12>` và gọi trực tiếp reusable workflow `Deploy AI Agent to Azure DEV` (`workflow_call`).

Chạy thủ công khi cần:

```powershell
# Chỉ build & push image (mặc định deploy_after_publish=false)
gh workflow run "Publish AI Image (GHCR)" --repo Tanh1603/homecare-ai-agent -f deploy_after_publish=false

# Build, push và deploy ngay kèm Alembic migration
gh workflow run "Publish AI Image (GHCR)" --repo Tanh1603/homecare-ai-agent -f deploy_after_publish=true -f run_ai_migrations=true
```

---

## 8. Migration cơ sở dữ liệu bằng Alembic (`ai-migrate`)

- Khi `RUN_AI_MIGRATIONS=true` (mặc định), `deploy.sh` chạy container one-shot `homecare-ai-migrate` (`alembic upgrade head`) **trước** khi khởi động `ai-api` và `ai-worker`. Nếu migration lỗi, deployment lập tức dừng với mã thoát khác 0 và **không cập nhật `releases/current.env`**.
- **Khi nào có thể bỏ qua migration (`run_ai_migrations=false`):** Khi chỉ sửa prompt/agent/config hoặc khi chạy rollback image mà không có thay đổi schema Alembic.

---

## 9. Triển khai `ai-api` và `ai-worker`

Chạy tay workflow **`Deploy AI Agent to Azure DEV`** (`.github/workflows/deploy-azure.yml`):

```powershell
gh workflow run "Deploy AI Agent to Azure DEV" --repo Tanh1603/homecare-ai-agent `
  -f action=deploy `
  -f ai_image_tag=sha-<12-hex> `
  -f run_ai_migrations=true
gh run watch --repo Tanh1603/homecare-ai-agent
```

---

## 10. Xác minh Health Check & Readiness

```powershell
az vm run-command invoke `
  --resource-group rg-homecare-dev `
  --name vm-homecare-dev `
  --command-id RunShellScript `
  --scripts "docker compose --env-file /opt/homecare/ai-agent/.env -f /opt/homecare/ai-agent/compose.azure.yml ps && bash /opt/homecare/ai-agent/healthcheck.sh"
```

`healthcheck.sh` xác minh:
1. Cả 2 container `homecare-ai-api` và `homecare-ai-worker` ở trạng thái `healthy`/`running`.
2. `homecare-ai-api` trả `200` tại `http://127.0.0.1:8000/ready`.
3. Process `homecare_ai.worker` đang chạy trong `homecare-ai-worker`.
4. Kiểm tra không-chặn (non-blocking) khả năng gọi `http://gateway:8080/actuator/health` trên `homecare-network`.

---

## 11. Tích hợp với Backend (`homecare-api`)

### Bảng ánh xạ cấu hình chéo giữa 2 repository (đã xác minh từ source code)

| `homecare-api` (`deploy/azure/.env`) | `homecare-ai-agent` (`deploy/azure/.env`) | Mục đích |
|---|---|---|
| `INTERNAL_GATEWAY_SECRET` | `AI_GATEWAY_SECRET` | Xác thực header `X-Internal-Gateway-Secret` giữa Gateway và AI |
| `REDIS_URL` | `AI_REDIS_URL` | Aiven Redis TLS (AI Redis Streams & session/cache) |
| `RABBITMQ_URL` | `AI_RABBITMQ_URL` | CloudAMQP AMQPS (async worker events) |
| `SUPABASE_JWT_ISSUER` | `AI_JWT_ISSUER` | Xác thực `iss` trong JWT của người dùng |
| `SUPABASE_JWT_AUDIENCE` | `AI_JWT_AUDIENCE` | Xác thực `aud` (`authenticated`) |
| `SUPABASE_JWKS_URI` | `AI_JWKS_URL` | Public JWKS endpoint của Supabase Auth |

- **Định tuyến nội bộ trên `homecare-network`:**
  - `AI → Gateway`: `http://gateway:8080`
  - `Gateway → AI`: `http://ai-api:8000` (tất cả đường dẫn `/api/v1/ai/**`)

---

## 12. Triển khai các bản phát hành tiếp theo

- Merge PR vào `main` → `CI` → `Publish AI Image (GHCR)` (`sha-<12>`) → `Deploy AI Agent to Azure DEV` tự động chạy độc lập với `homecare-api`.
- Nếu VM đang `deallocated`, workflow tự bỏ qua an toàn; sau khi bật VM, chạy `Deploy AI Agent to Azure DEV` với `ai_image_tag=sha-<12>`.

---

## 13. Rollback thủ công

`rollback.sh` chỉ lùi image tag theo `/opt/homecare/ai-agent/releases/previous.env` với `RUN_AI_MIGRATIONS=false` (**không tự downgrade Alembic schema trên Neon**). Chỉ chạy sau khi xác nhận schema hiện tại tương thích ngược:

```powershell
gh workflow run "Deploy AI Agent to Azure DEV" --repo Tanh1603/homecare-ai-agent `
  -f action=rollback `
  -f confirm_schema_compat=true
```

---

## 14. Xử lý sự cố & Khôi phục

```powershell
# Xem log AI API và AI Worker trên VM
az vm run-command invoke `
  --resource-group rg-homecare-dev `
  --name vm-homecare-dev `
  --command-id RunShellScript `
  --scripts "docker logs --tail 100 homecare-ai-api && echo '--- WORKER ---' && docker logs --tail 100 homecare-ai-worker"
```

| Sự cố | Nguyên nhân | Cách khắc phục |
|---|---|---|
| `OIDC login` fail (`AADSTS700213`) | GitHub gửi immutable subject (`repo:<owner>@<owner_id>/<repo>@<repo_id>:environment:azure-dev`) nhưng `id-homecare-ai-deploy-dev` mới chỉ có legacy subject | Từ `homecare-api/`, chạy `.\deploy\azure\bootstrap.ps1 -RoleScope ai-deploy -Location eastasia -UseImmutableOidc` rồi re-run workflow |
| `ai-migrate` fail | Sai `AI_DATABASE_URL` (phải dùng `postgresql+psycopg://`), thiếu `?sslmode=require`, hoặc `AI_MIGRATION_DATABASE_URL` trỏ khác host/db | Kiểm tra Neon URI, chạy lại `sync-env.ps1` rồi re-run deploy |
| `401 / 403` khi Gateway gọi AI | `AI_GATEWAY_SECRET` không khớp `INTERNAL_GATEWAY_SECRET` hoặc sai `AI_JWKS_URL` | Đối chiếu bảng ánh xạ ở Mục 11 và chạy lại `sync-env.ps1` |
| `LLM timeout` / `429 Rate Limit` | Model chậm hoặc vượt quota API key | Tăng `LLM_TIMEOUT_SECONDS` (≤ 300s), kiểm tra quota key hoặc đổi `LLM_MODEL` |
| `Name or service not known: gateway` | Container `api-gateway` chưa chạy hoặc chưa nối `homecare-network` | Kiểm tra `homecare-api` đang chạy trên `homecare-network` |
