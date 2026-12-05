# Implementation Plan – F02 Isolated HomeCare Research Environment

[Specification](spec.md) · [Readiness](../../docs/planning/core-readiness.md)

## Summary

Start with the existing Java infrastructure and Android Manual path. Use a separately identified, least-privilege target and prove resets and the complete paid-repair Manual lifecycle through S9 after provisioning. F02 is not accepted until actual HomeCare evidence exists. The 2026-12-05 scope approval supersedes request-submission-only acceptance; keep the existing provisioning evidence below.

## Technical Context

Existing Compose declares fixed container names, shared network names and database ports. Do not launch the development definitions unmodified. For a new target use distinct project, network and volume names, explicit loopback Gateway bind and no infrastructure host ports. Validate effective Compose configuration against isolation expectations before starting. Use actual Java image refs and schema, isolate outbox consumers and disable or route external effects to controlled test destinations. Operator owns credential provisioning and reset. Use checked-in fixtures without personal information and existing Manual APIs.

Pipe rendered Compose JSON into `scripts/verify_f02_isolation.py -` before launch because Compose expands credential environment variables. This static preflight checks names, external networks/volumes and published ports, but cannot prove identity, data or external-effect isolation. Do not print rendered JSON into a chat or log.

## Constitution Check

I/III/IV: Java authorization and transaction ownership, Android Manual independent of AI. VII/VIII: actual domain outcomes and repeatable isolated fixtures. IX–XI: validate isolation and the Manual route before claiming readiness, reuse existing infrastructure and keep credentials outside source. XII: no AI research writes.

## Project Structure

Canonical artifacts remain here. Provisioning changes belong in the API repo if a new target is selected. Android remains on the existing Manual workflow unless verified gaps require the smallest approved fix. Study evidence exports are sanitized and stored outside reset scope.

## Complexity Tracking

No governance exception. The owner authorized a new local target. Test-account issuance and service-side effect isolation still require verification. Real S9 execution requires deployed Java services, isolated fixtures and Android access.

## Provisioning evidence

- **2026-12-05 current local infrastructure:** API commit `b26cb06` adds `homecare-api/compose.f02.infra.yml`; AI commit `f0d08df` adds its isolation preflight and tests. The rendered config passed preflight, while the shared development Compose was rejected with 12 isolation violations. The private `homecare-f02_private` network and three namespaced volumes were created. Docker reported PostgreSQL and RabbitMQ healthy, Redis running, no published host ports, and PostgreSQL readback found all seven expected service databases. Credentials are in ignored `.env.f02.local`; no values are recorded here. This proves only local infrastructure isolation, not application/auth/external-effect isolation or F02 acceptance.

- An earlier `homecare-f02` run had a private Compose network, three namespaced volumes and no published infrastructure ports. The seven service databases existed; Redis and RabbitMQ passed their local checks. On 2026-12-05 only shared development containers/networks/volumes were present in Docker inventory, so this historical run is not a current target.
- The first bootstrap exposed CRLF in the PostgreSQL shell script. The API repo now enforces LF for that path. The overlay health check queries the final expected database over TCP, and the retry used a fresh namespace. The failed stack was stopped with its data preserved.
- The existing app Compose inherits per-service env files, container names, a shared network and a development Gateway secret. Running it unchanged would invalidate isolation. The existing Supabase config has its own development namespace and fixed ports. Existing Android test support includes fake repositories, so those tests cannot establish actual Manual acceptance.
- Next evidence requires isolated Auth/Storage and synthetic accounts, a local Gateway and actual Java services with source/image provenance, and controlled external effects. The local image inventory did not include Media Service or Supabase, and no Supabase CLI was found on PATH. S4 requires a functioning isolated issuer and Gateway. S9 additionally requires fixtures, reset readbacks and the authenticated Android Manual check.
