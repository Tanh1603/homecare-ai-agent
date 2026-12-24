# Triển khai độc lập `homecare-ai-agent` trên Azure VM

Repository này quản lý toàn bộ vòng đời build, publish GHCR, migration Alembic, deploy, healthcheck và rollback cho **HomeCare AI Agent** (`/opt/homecare/ai-agent`) trên Azure VM dùng chung với `homecare-api`.

- **Hạ tầng Azure (Bicep, VM, cloud-init, Caddy HTTPS, network `homecare-network`):** do `homecare-api` quản lý.
- **Stack này sở hữu:** `homecare-ai-migrate` (one-shot Alembic), `homecare-ai-api` (`:8000` nội bộ, không mở port public), `homecare-ai-worker`.
- **Giao tiếp với API Gateway:** qua external Docker network `homecare-network` (`AI_GATEWAY_URL=http://gateway:8080`, chiều ngược lại Gateway gọi `http://ai-api:8000`).

## 1. Thiết lập lần đầu

1. Chạy `homecare-api/deploy/azure/bootstrap.ps1` ở vai trò `-RoleScope ai-deploy` (idempotent, tái sử dụng RG & Environment `azure-dev`, cấp quyền tối thiểu `Virtual Machine Contributor` chỉ trên `vm-homecare-dev`, phát hiện drift biến trước khi sửa):
   ```powershell
   powershell -ExecutionPolicy Bypass -File ..\homecare-api\deploy\azure\bootstrap.ps1 `
     -RoleScope ai-deploy `
     -ResourceGroup rg-homecare-dev `
     -Location southeastasia `
     -VmName vm-homecare-dev `
     -IdentityName id-homecare-ai-deploy-dev `
     -GitHubRepo homecare-ai-agent `
     -AllowedBranch main
   ```
   *(Nếu repo bật OIDC subject mới, thêm `-UseImmutableOidc`. Kiểm tra toàn bộ cấu hình trước khi deploy bằng `..\homecare-api\deploy\azure\preflight.ps1`.)*
2. Tạo file `/opt/homecare/ai-agent/.env` an toàn trên Azure VM (`chmod 600`, không truyền secret qua CLI args hay commit vào Git):
   ```bash
   sudo install -d -m 750 /opt/homecare/ai-agent /opt/homecare/ai-agent/releases
   sudo install -m 600 /dev/null /opt/homecare/ai-agent/.env
   sudo nano /opt/homecare/ai-agent/.env
   ```
   Điền theo mẫu `deploy/azure/.env.azure.example`:
   - `AI_DATABASE_URL`: Neon direct connection string (script `deploy.sh` không `source` `.env` bằng Bash nên chuỗi có `&` như `?sslmode=require&channel_binding=require` hoạt động an toàn).
   - `AI_REDIS_URL` (`rediss://...` — Aiven Redis TLS), `AI_RABBITMQ_URL` (`amqps://...` — CloudAMQP AMQPS).
   - `LLM_API_KEY`, `AI_GATEWAY_SECRET` (khớp với `INTERNAL_GATEWAY_SECRET` của `homecare-api`).
   - `GHCR_USERNAME` và `GHCR_READ_TOKEN`: dùng **GitHub Classic PAT** chỉ có scope **`read:packages`** để pull image private từ `ghcr.io`.

## 2. Luồng CI/CD

- **Pull Request:** chỉ chạy `CI` (lint, pyright, pytest).
- **Merge vào `main`:** `CI` → `Publish AI Image (GHCR)` (`sha-<12>`) → gọi trực tiếp reusable workflow `Deploy AI Agent to Azure DEV` (`workflow_call`) với đúng `ai_image_tag` và `ref_sha`.
- **Độ tin cậy triển khai:**
  - Kiểm tra `PowerState` trước — không tự bật VM đang `deallocated`.
  - Chạy script trên VM rõ ràng bằng `bash`, kiểm tra mã thoát thực tế (`HOMECARE_REMOTE_EXIT=0`) thay vì chỉ tin exit code của Azure CLI, và retry có giới hạn (`20s → 40s → 80s`) khi đụng Run Command đồng thời với `homecare-api`.
  - Hỗ trợ `run_ai_migrations=false` khi cần bỏ qua bước `ai-migrate`.
- **Rollback thủ công:** chạy workflow `Deploy AI Agent to Azure DEV` → `action=rollback`, `confirm_schema_compat=true` (chỉ lùi image tag theo `/opt/homecare/ai-agent/releases/previous.env`, `RUN_AI_MIGRATIONS=false`, không tự downgrade schema Alembic).
