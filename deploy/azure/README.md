# Triển khai độc lập `homecare-ai-agent` trên Azure VM

Repository này quản lý toàn bộ vòng đời build, publish GHCR, migration Alembic, deploy, healthcheck và rollback cho **HomeCare AI Agent** (`/opt/homecare/ai-agent`) trên Azure VM dùng chung với `homecare-api`.

- **Hạ tầng Azure (Bicep, VM, cloud-init, Caddy HTTPS, network `homecare-network`):** do `homecare-api` quản lý.
- **Stack này sở hữu:** `homecare-ai-migrate` (one-shot Alembic), `homecare-ai-api` (`:8000` nội bộ, không mở port public), `homecare-ai-worker`.
- **Giao tiếp với API Gateway:** qua external Docker network `homecare-network` (`AI_GATEWAY_URL=http://gateway:8080`, chiều ngược lại Gateway gọi `http://ai-api:8000`).

## 1. Thiết lập lần đầu

1. Chạy `homecare-api/deploy/azure/bootstrap.ps1` cho repo `homecare-ai-agent` để tạo OIDC Identity riêng (`id-homecare-ai-deploy-dev`) và GitHub Environment `azure-dev`:
   ```powershell
   powershell -ExecutionPolicy Bypass -File ..\homecare-api\deploy\azure\bootstrap.ps1 `
     -ResourceGroup rg-homecare-dev `
     -Location southeastasia `
     -VmName vm-homecare-dev `
     -IdentityName id-homecare-ai-deploy-dev `
     -GitHubRepo homecare-ai-agent `
     -AllowedBranch main
   ```
2. Trên Azure VM, copy `deploy/azure/.env.azure.example` → `/opt/homecare/ai-agent/.env` (`chmod 600`), điền Neon `AI_DATABASE_URL`, Aiven `AI_REDIS_URL` (`rediss://`), CloudAMQP `AI_RABBITMQ_URL` (`amqps://`), `LLM_API_KEY`, `AI_GATEWAY_SECRET` (khớp với `INTERNAL_GATEWAY_SECRET` của `homecare-api`) và `GHCR_READ_TOKEN`.

## 2. Luồng CI/CD

- **Pull Request:** chỉ chạy `CI` (lint, pyright, pytest).
- **Merge vào `main`:** `CI` → `Publish AI Image (GHCR)` (`sha-<12>`) → `Deploy AI Agent to Azure DEV` (qua Azure VM Run Command có retry/backoff khi đụng deploy đồng thời với `homecare-api`, không bao giờ tự bật VM đang `deallocated`).
- **Rollback thủ công:** chạy workflow `Deploy AI Agent to Azure DEV` → `action=rollback`, `confirm_schema_compat=true` (chỉ lùi image tag, không tự downgrade schema Alembic).
