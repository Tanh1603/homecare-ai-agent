import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm
from pydantic_ai.models.test import TestModel
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.auth import SupabaseJwtVerifier
from homecare_ai.clients.homecare import HomeCareClient, HomeCareClients
from homecare_ai.config import Settings
from homecare_ai.conversation.repository import Base, ConversationStore
from homecare_ai.conversation.schemas import TurnInput
from homecare_ai.conversation.service import ConversationService
from homecare_ai.main import create_app
from homecare_ai.tools.references import ReferenceRegistry

ISSUER = "https://project.supabase.co/auth/v1"
AUDIENCE = "authenticated"
KID = "api-test-key"


GW_SECRET = "test-gw-secret"


def _gw_headers(
    token: str | None = None, *, extra: dict[str, str] | None = None
) -> dict[str, str]:
    headers = {"X-Internal-Gateway-Secret": GW_SECRET}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if extra:
        headers.update(extra)
    return headers


def _make_jwt(
    private_key: ec.EllipticCurvePrivateKey,
    subject: str = "customer-1",
    roles: list[str] | None = None,
) -> str:
    now = datetime.now(UTC)
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
        "app_metadata": {"roles": roles if roles is not None else ["CUSTOMER"]},
    }
    return jwt.encode(claims, private_key, algorithm="ES256", headers={"kid": KID})


def _test_settings(tmp_path: Path, **overrides: Any) -> Settings:
    db_file = tmp_path / "ai_api_test.db"
    config: dict[str, Any] = {
        "_env_file": None,
        "ai_database_url": f"sqlite:///{db_file.as_posix()}",
        "ai_jwt_issuer": ISSUER,
        "ai_jwt_audience": AUDIENCE,
        "ai_jwks_url": "https://project.supabase.co/auth/v1/.well-known/jwks.json",
        "ai_gateway_secret": GW_SECRET,
    }
    config.update(overrides)
    return Settings(**config)


def _unavailable_reply_model() -> Any:
    """FunctionModel supporting Layer 2 IntentResult and Layer 4 unavailable ReplyPlan."""
    from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
    from pydantic_ai.models.function import AgentInfo, FunctionModel

    def _fn(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if info.output_tools and "primary_intent" in (
            info.output_tools[0].parameters_json_schema.get("properties") or {}
        ):
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="final_result",
                        args={"primary_intent": "service_discovery"},
                    )
                ]
            )
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name="final_result",
                    args={"kind": "unavailable"},
                )
            ]
        )

    return FunctionModel(_fn)


def _setup_app(tmp_path: Path, *, with_auth: bool = True):
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk = ECAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    jwk.update({"kid": KID, "alg": "ES256", "use": "sig"})
    settings = _test_settings(
        tmp_path,
        **({} if with_auth else {"ai_jwt_issuer": None, "ai_jwks_url": None}),
    )
    engine = create_engine(settings.ai_database_url)
    Base.metadata.create_all(engine)
    engine.dispose()

    verifier = None
    if with_auth:

        async def jwks_transport(_: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"keys": [jwk]})

        verifier = SupabaseJwtVerifier(
            issuer=ISSUER,
            audience=AUDIENCE,
            jwks_url=str(settings.ai_jwks_url),
            client=httpx.AsyncClient(transport=httpx.MockTransport(jwks_transport)),
        )

    model = _unavailable_reply_model()
    app = create_app(settings, model=model, jwt_verifier=verifier)
    return app, private_key


def test_fail_closed_when_jwt_verification_is_unconfigured(tmp_path: Path) -> None:
    app, _ = _setup_app(tmp_path, with_auth=False)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 200
        # Direct hit without gateway secret -> 403 ACCESS_DENIED
        no_secret = client.post("/api/v1/ai/conversations")
        assert no_secret.status_code == 403
        assert no_secret.json()["errorCode"] == "ACCESS_DENIED"
        # With gateway secret but no JWT verifier -> 503 SERVICE_UNAVAILABLE
        resp = client.post("/api/v1/ai/conversations", headers=_gw_headers())
        assert resp.status_code == 503
        assert resp.json()["errorCode"] == "SERVICE_UNAVAILABLE"

    no_gw_dir = tmp_path / "no-secret"
    no_gw_dir.mkdir(parents=True, exist_ok=True)
    no_gw_secret_app = create_app(
        _test_settings(no_gw_dir, ai_gateway_secret=None),
        model=TestModel(call_tools=[], custom_output_args={"kind": "unavailable"}),
    )
    with TestClient(no_gw_secret_app) as client:
        unconfigured_secret = client.post(
            "/api/v1/ai/conversations", headers=_gw_headers()
        )
        assert unconfigured_secret.status_code == 503
        assert unconfigured_secret.json()["errorCode"] == "SERVICE_UNAVAILABLE"


def test_run_creation_returns_queued_id_and_preserves_owner_scope(
    tmp_path: Path,
) -> None:
    app, private_key = _setup_app(tmp_path)
    owner = _make_jwt(private_key, subject="customer-1")
    other = _make_jwt(private_key, subject="customer-2")
    with TestClient(app) as client:
        app.state.gateway_http = httpx.AsyncClient(
            base_url="https://gateway.test",
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"success": True, "data": []})
            ),
        )
        created = client.post("/api/v1/ai/conversations", headers=_gw_headers(owner))
        assert created.status_code == 201
        cid = created.json()["data"]["id"]
        payload = {
            "message_id": str(uuid4()),
            "expected_version": 0,
            "message": "Xin chào HomeCare",
        }

        response = client.post(
            f"/api/v1/ai/conversations/{cid}/runs",
            json=payload,
            headers=_gw_headers(owner),
        )

        assert response.status_code == 202
        run = response.json()["data"]
        assert run["status"] == "QUEUED"
        assert run["message_id"] == payload["message_id"]
        assert run["version"] == 1
        UUID(run["run_id"])
        replay = client.post(
            f"/api/v1/ai/conversations/{cid}/runs",
            json=payload,
            headers=_gw_headers(owner),
        )
        assert replay.status_code == 202
        assert replay.json()["data"]["run_id"] == run["run_id"]
        changed = client.post(
            f"/api/v1/ai/conversations/{cid}/runs",
            json={**payload, "message": "Khác nội dung"},
            headers=_gw_headers(owner),
        )
        assert changed.status_code == 409
        stored = client.get(
            f"/api/v1/ai/conversations/{cid}/runs/{run['run_id']}",
            headers=_gw_headers(owner),
        )
        assert stored.status_code == 200
        assert stored.json()["data"]["status"] == "QUEUED"
        assert owner not in str(
            app.state.conversation_service._store.get_turn(
                "customer-1", UUID(cid), UUID(run["run_id"])
            ).prepared_context
        )
        foreign = client.get(
            f"/api/v1/ai/conversations/{cid}/runs/{run['run_id']}",
            headers=_gw_headers(other),
        )
        assert foreign.status_code == 404


def test_run_sse_replays_events_and_cancel_is_owner_scoped(tmp_path: Path) -> None:
    from homecare_ai.stream import RunEvent

    app, private_key = _setup_app(tmp_path)
    owner = _make_jwt(private_key, subject="customer-1")
    other = _make_jwt(private_key, subject="customer-2")
    with TestClient(app) as client:
        app.state.gateway_http = httpx.AsyncClient(
            base_url="https://gateway.test",
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"success": True, "data": []})
            ),
        )
        cid = client.post(
            "/api/v1/ai/conversations", headers=_gw_headers(owner)
        ).json()["data"]["id"]
        queued = client.post(
            f"/api/v1/ai/conversations/{cid}/runs",
            json={"message_id": str(uuid4()), "expected_version": 0, "message": "Chào"},
            headers=_gw_headers(owner),
        ).json()["data"]

        class FakeEvents:
            reads = 0

            async def ping(self):
                return True

            async def read_after(self, run_id, cursor, *, block_ms):
                self.reads += 1
                return [
                    RunEvent("1-0", "delta", {"text": "Xin "}),
                    RunEvent("1-1", "done", {"status": "COMPLETED"}),
                ]

        fake = FakeEvents()
        app.state.run_events = fake
        foreign = client.get(
            f"/api/v1/ai/conversations/{cid}/runs/{queued['run_id']}/stream",
            headers=_gw_headers(other),
        )
        assert foreign.status_code == 404
        assert fake.reads == 0
        replay = client.get(
            f"/api/v1/ai/conversations/{cid}/runs/{queued['run_id']}/stream",
            headers=_gw_headers(owner, extra={"Last-Event-ID": "0-0"}),
        )
        assert replay.status_code == 200
        assert replay.headers["content-type"].startswith("text/event-stream")
        assert 'id: 1-0\nevent: delta\ndata: {"text":"Xin "}' in replay.text
        assert "id: 1-1\nevent: done" in replay.text
        denied = client.post(
            f"/api/v1/ai/conversations/{cid}/runs/{queued['run_id']}/cancel",
            headers=_gw_headers(other),
        )
        assert denied.status_code == 404
        cancelled = client.post(
            f"/api/v1/ai/conversations/{cid}/runs/{queued['run_id']}/cancel",
            headers=_gw_headers(owner),
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["data"]["status"] == "CANCELLED"


def test_completed_run_recovers_when_redis_history_has_expired(tmp_path: Path) -> None:
    app, private_key = _setup_app(tmp_path)
    owner = _make_jwt(private_key, subject="customer-1")
    with TestClient(app) as client:
        app.state.gateway_http = httpx.AsyncClient(
            base_url="https://gateway.test",
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"success": True, "data": []})
            ),
        )
        cid = client.post(
            "/api/v1/ai/conversations", headers=_gw_headers(owner)
        ).json()["data"]["id"]
        run_id = client.post(
            f"/api/v1/ai/conversations/{cid}/runs",
            json={"message_id": str(uuid4()), "expected_version": 0, "message": "Chào"},
            headers=_gw_headers(owner),
        ).json()["data"]["run_id"]
        store = app.state.conversation_service._store
        claimed = store.claim_run(UUID(run_id), "test-worker", 30)
        assert claimed is not None
        assert store.finish_run(
            UUID(run_id), "test-worker", "Xin chào", lease_epoch=claimed.lease_epoch
        )

        class EmptyEvents:
            alive = False

            async def ping(self):
                return self.alive

            async def read_after(self, run_id, cursor, *, block_ms):
                return []

        app.state.run_events = EmptyEvents()
        unavailable = client.get(
            f"/api/v1/ai/conversations/{cid}/runs/{run_id}/stream",
            headers=_gw_headers(owner),
        )
        assert unavailable.status_code == 503
        app.state.run_events.alive = True
        response = client.get(
            f"/api/v1/ai/conversations/{cid}/runs/{run_id}/stream",
            headers=_gw_headers(owner, extra={"Last-Event-ID": "999-0"}),
        )
        assert response.status_code == 200
        assert "event: done" in response.text
        assert '"reply": "Xin chào"' in response.text
        assert "id:" not in response.text


def test_conversation_endpoints_enforce_auth_ownership_idempotency_and_runs(
    tmp_path: Path,
) -> None:
    app, private_key = _setup_app(tmp_path, with_auth=True)
    cust1_token = _make_jwt(private_key, subject="customer-1")
    cust2_token = _make_jwt(private_key, subject="customer-2")
    org_token = _make_jwt(private_key, subject="org-owner-1", roles=["ORG_OWNER"])

    with TestClient(app) as client:
        app.state.gateway_http = httpx.AsyncClient(
            base_url="https://gateway.test",
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200,
                    json={
                        "success": True,
                        "data": [
                            {
                                "id": str(uuid4()),
                                "provinceCode": "79",
                                "wardCode": "26734",
                                "defaultShipping": True,
                            }
                        ],
                    },
                )
            ),
        )
        # Missing gateway secret -> 403
        assert client.post("/api/v1/ai/conversations").status_code == 403
        # Missing bearer -> 401
        unauth = client.post("/api/v1/ai/conversations", headers=_gw_headers())
        assert unauth.status_code == 401
        assert unauth.json()["errorCode"] == "UNAUTHENTICATED"
        # Org scope header -> 403
        org_header = client.post(
            "/api/v1/ai/conversations",
            headers=_gw_headers(cust1_token, extra={"X-Organization-Id": str(uuid4())}),
        )
        assert org_header.status_code == 403
        assert org_header.json()["errorCode"] == "ACCESS_DENIED"
        # Non-customer role -> 403
        assert (
            client.post(
                "/api/v1/ai/conversations",
                headers=_gw_headers(org_token),
            ).status_code
            == 403
        )

        # Create conversation -> 201 using server condition & ApiEnvelope
        create_resp = client.post(
            "/api/v1/ai/conversations",
            headers=_gw_headers(cust1_token, extra={"X-Correlation-Id": "corr-ai-1"}),
        )
        assert create_resp.status_code == 201
        assert create_resp.headers["X-Correlation-Id"] == "corr-ai-1"
        body = create_resp.json()
        assert body["success"] is True
        assert body["code"] == 201
        assert body["traceId"] == "corr-ai-1"
        conv = body["data"]
        conv_id = conv["id"]
        assert "condition" not in conv
        assert conv["version"] == 0
        assert conv["created_at"] and conv["updated_at"]

        # Create a second conversation to verify pagination limit
        second_resp = client.post(
            "/api/v1/ai/conversations", headers=_gw_headers(cust1_token)
        )
        assert second_resp.status_code == 201

        # List & paginate owned conversations
        list_resp = client.get(
            "/api/v1/ai/conversations?limit=1",
            headers=_gw_headers(cust1_token),
        )
        assert list_resp.status_code == 200
        assert len(list_resp.json()["data"]) == 1
        all_resp = client.get(
            "/api/v1/ai/conversations",
            headers=_gw_headers(cust1_token),
        )
        assert {c["id"] for c in all_resp.json()["data"]} == {
            conv_id,
            second_resp.json()["data"]["id"],
        }

        # Cross-owner isolation -> 404 without leaking existence
        foreign_resp = client.get(
            f"/api/v1/ai/conversations/{conv_id}",
            headers=_gw_headers(cust2_token),
        )
        assert foreign_resp.status_code == 404
        assert foreign_resp.json()["errorCode"] == "NOT_FOUND"

        # Send message -> 201, replay identical -> 200, conflict message_id/version -> 409
        msg_id = str(uuid4())
        msg_payload = {
            "message_id": msg_id,
            "expected_version": 0,
            "message": "Kiểm tra thiết bị giúp mình",
        }
        turn_resp = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json=msg_payload,
            headers=_gw_headers(cust1_token),
        )
        assert turn_resp.status_code == 201
        turn = turn_resp.json()["data"]
        assert turn["version"] == 1
        assert turn["status"] == "COMPLETED"
        run_id = turn["run_id"]
        UUID(run_id)

        replay_resp = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json=msg_payload,
            headers=_gw_headers(cust1_token),
        )
        assert replay_resp.status_code == 200
        assert replay_resp.json()["data"]["run_id"] == run_id

        mismatch_resp = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": msg_id,
                "expected_version": 0,
                "message": "Changed text",
            },
            headers=_gw_headers(cust1_token),
        )
        assert mismatch_resp.status_code == 409
        assert mismatch_resp.json()["errorCode"] == "CONFLICT"

        stale_resp = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": str(uuid4()),
                "expected_version": 0,
                "message": "Stale version",
            },
            headers=_gw_headers(cust1_token),
        )
        assert stale_resp.status_code == 409

        # Get persisted run -> 200 for owner, 404 for another customer
        run_resp = client.get(
            f"/api/v1/ai/conversations/{conv_id}/runs/{run_id}",
            headers=_gw_headers(cust1_token),
        )
        assert run_resp.status_code == 200
        assert run_resp.json()["data"]["run_id"] == run_id
        assert (
            client.get(
                f"/api/v1/ai/conversations/{conv_id}/runs/{run_id}",
                headers=_gw_headers(cust2_token),
            ).status_code
            == 404
        )


def test_address_id_resolves_confirmed_area_or_rejects_foreign_address(
    tmp_path: Path,
) -> None:
    app, private_key = _setup_app(tmp_path, with_auth=True)
    cust1_token = _make_jwt(private_key, subject="customer-1")
    valid_addr = str(uuid4())
    foreign_addr = str(uuid4())
    outage_addr = str(uuid4())
    seen_requests: list[tuple[str, str | None, str | None]] = []

    async def gateway_transport(request: httpx.Request) -> httpx.Response:
        seen_requests.append(
            (
                request.url.path,
                request.headers.get("Authorization"),
                request.headers.get("X-Correlation-Id"),
            )
        )
        if request.url.path == f"/api/v1/addresses/{valid_addr}":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "id": valid_addr,
                        "provinceCode": "01",
                        "wardCode": "00004",
                    },
                },
            )
        if request.url.path == f"/api/v1/addresses/{outage_addr}":
            return httpx.Response(503, json={"success": False})
        return httpx.Response(404, json={"success": False})

    with TestClient(app) as client:
        app.state.gateway_http = httpx.AsyncClient(
            base_url="https://gateway.test",
            transport=httpx.MockTransport(gateway_transport),
        )
        conv_id = client.post(
            "/api/v1/ai/conversations",
            headers=_gw_headers(cust1_token),
        ).json()["data"]["id"]

        ok_msg_id = str(uuid4())
        ok_payload = {
            "message_id": ok_msg_id,
            "expected_version": 0,
            "message": "Tìm dịch vụ tại địa chỉ này",
            "address_id": valid_addr,
        }
        ok_resp = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json=ok_payload,
            headers=_gw_headers(cust1_token, extra={"X-Correlation-Id": "corr-addr"}),
        )
        assert ok_resp.status_code == 201
        assert ok_resp.json()["data"]["reply_kind"] == "unavailable"
        user_scoped = [
            req for req in seen_requests if req[0] != "/api/v1/service-categories"
        ]
        assert user_scoped == [
            (f"/api/v1/addresses/{valid_addr}", f"Bearer {cust1_token}", "corr-addr")
        ]

        # Foreign conversation must fail 404 before resolving address_id
        seen_requests.clear()
        foreign_conv = client.post(
            f"/api/v1/ai/conversations/{uuid4()}/messages",
            json=ok_payload,
            headers=_gw_headers(cust1_token),
        )
        assert foreign_conv.status_code == 404
        assert seen_requests == []

        # Advance conversation version, then replay old message_id -> 200 without upstream call
        client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": str(uuid4()),
                "expected_version": 1,
                "message": "Bước tiếp theo",
                "address_id": valid_addr,
            },
            headers=_gw_headers(cust1_token),
        )
        seen_requests.clear()
        late_replay = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json=ok_payload,
            headers=_gw_headers(cust1_token),
        )
        assert late_replay.status_code == 200
        assert late_replay.json()["data"]["run_id"] == ok_resp.json()["data"]["run_id"]
        assert late_replay.json()["data"]["reply_kind"] == "unavailable"
        assert seen_requests == []

        bad_resp = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": str(uuid4()),
                "expected_version": 2,
                "message": "Thử địa chỉ người khác",
                "address_id": foreign_addr,
            },
            headers=_gw_headers(cust1_token),
        )
        assert bad_resp.status_code == 422
        assert bad_resp.json()["errorCode"] == "VALIDATION_FAILED"

        outage_resp = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": str(uuid4()),
                "expected_version": 2,
                "message": "Địa chỉ lúc upstream lỗi",
                "address_id": outage_addr,
            },
            headers=_gw_headers(cust1_token),
        )
        assert outage_resp.status_code == 503
        assert outage_resp.json()["errorCode"] == "SERVICE_UNAVAILABLE"


@pytest.mark.asyncio
async def test_cumulative_budget_and_corrupt_condition_and_cd_modes() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    store = ConversationStore(sessions)
    tight_opts: dict[str, Any] = {
        "_env_file": None,
        "agent_request_limit": 1,
        "agent_total_token_limit": 5000,
        "agent_tool_call_limit": 5,
    }
    tight_settings = Settings(**tight_opts)
    service = ConversationService(
        tight_settings,
        _unavailable_reply_model(),
        store,
    )

    async with httpx.AsyncClient(base_url="https://gateway.test") as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        # Turn 1 consumes 1 request; turn 2 hits cumulative UsageLimitExceeded
        conv_b = await service.create("customer-1")
        first = await service.process_turn(
            "customer-1",
            conv_b.id,
            TurnInput(message_id=uuid4(), expected_version=0, message="Turn 1"),
            deps,
        )
        assert first.status == "COMPLETED"
        assert first.usage["requests"] == 1

        second = await service.process_turn(
            "customer-1",
            conv_b.id,
            TurnInput(message_id=uuid4(), expected_version=1, message="Turn 2"),
            deps,
        )
        # Per-turn budget allows subsequent turns in the same conversation to complete cleanly
        assert second.status == "COMPLETED"
        assert second.usage["requests"] == 1

        # Legacy conversations with old condition column remain runnable under unified 1+3 runtime
        from homecare_ai.conversation.repository import ConversationRow

        conv_legacy = await service.create("customer-1")
        with sessions.begin() as db:
            row = db.get(ConversationRow, str(conv_legacy.id))
            assert row is not None
            row.condition = "B"
        legacy_turn = await service.process_turn(
            "customer-1",
            conv_legacy.id,
            TurnInput(message_id=uuid4(), expected_version=0, message="Legacy turn"),
            deps,
        )
        assert legacy_turn.status == "COMPLETED"

    engine.dispose()


@pytest.mark.asyncio
async def test_cancelled_turn_releases_busy_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    store = ConversationStore(sessionmaker(bind=engine))
    service = ConversationService(
        Settings.model_construct(),
        TestModel(call_tools=[]),
        store,
    )

    async def cancelled_run_turn(*args: Any, **kwargs: Any) -> Any:
        raise asyncio.CancelledError()

    monkeypatch.setattr("homecare_ai.conversation.service.run_turn", cancelled_run_turn)

    async with httpx.AsyncClient(base_url="https://gateway.test") as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        conv = await service.create("customer-1")
        with pytest.raises(asyncio.CancelledError):
            await service.process_turn(
                "customer-1",
                conv.id,
                TurnInput(
                    message_id=uuid4(), expected_version=0, message="Test cancel"
                ),
                deps,
            )

    refreshed = await service.get_conversation("customer-1", conv.id)
    assert refreshed is not None
    assert refreshed.busy is False
    engine.dispose()


def test_multiturn_selection_reuses_persisted_refs_and_rejects_unknown_ref(
    tmp_path: Path,
) -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    token = _make_jwt(private_key, subject="customer-1")
    sel_dir = tmp_path / "sel"
    sel_dir.mkdir(parents=True, exist_ok=True)
    sel_settings = _test_settings(sel_dir)
    device_id = str(uuid4())
    captured_refs: list[str] = []

    async def gateway_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/addresses":
            return httpx.Response(200, json={"success": True, "data": []})
        if request.url.path == "/api/v1/devices":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "items": [
                            {
                                "id": device_id,
                                "name": "Máy lạnh phòng ngủ",
                                "deviceType": "AIR_CONDITIONER",
                                "status": "ACTIVE",
                            }
                        ],
                        "pagination": {
                            "page": 1,
                            "size": 20,
                            "totalItems": 1,
                            "totalPages": 1,
                        },
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "id": device_id,
                    "name": "Máy lạnh phòng ngủ",
                    "deviceType": "AIR_CONDITIONER",
                    "status": "ACTIVE",
                    "brand": "Daikin",
                },
            },
        )

    from pydantic_ai.messages import (
        ModelMessage,
        ModelResponse,
        ToolCallPart,
        ToolReturnPart,
        UserPromptPart,
    )
    from pydantic_ai.models.function import AgentInfo, FunctionModel

    def scripted(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if info.output_tools and "primary_intent" in (
            info.output_tools[0].parameters_json_schema.get("properties") or {}
        ):
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="final_result",
                        args={"primary_intent": "account_lookup"},
                    )
                ]
            )
        last_msg = messages[-1]
        for part in last_msg.parts:
            if isinstance(part, ToolReturnPart) and part.tool_name == "get_my_devices":
                payload = part.content
                if isinstance(payload, str):
                    import json

                    parsed = json.loads(payload)
                    captured_refs.append(parsed["items"][0]["ref"])
                    return ModelResponse(
                        parts=[
                            ToolCallPart(
                                tool_name="final_result",
                                args={
                                    "kind": "clarification",
                                    "requested_fields": ["device"],
                                },
                                tool_call_id="c-clarify",
                            )
                        ]
                    )
            if (
                isinstance(part, ToolReturnPart)
                and part.tool_name == "get_device_details"
            ):
                payload = part.content
                if isinstance(payload, str):
                    import json

                    parsed = json.loads(payload)
                    return ModelResponse(
                        parts=[
                            ToolCallPart(
                                tool_name="final_result",
                                args={
                                    "kind": "answer",
                                    "evidence_refs": [parsed["evidence_ref"]],
                                },
                                tool_call_id="c-answer",
                            )
                        ]
                    )
        user_text = " ".join(
            str(part.content)
            for part in last_msg.parts
            if isinstance(part, UserPromptPart)
        )
        if "[selected:device=" in user_text:
            selected = user_text.split("[selected:device=", 1)[1].split("]", 1)[0]
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="get_device_details",
                        args={"device_ref": selected},
                        tool_call_id="c-details",
                    )
                ]
            )
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name="get_my_devices",
                    args={},
                    tool_call_id="c-devices",
                )
            ]
        )

    app_sel = create_app(
        sel_settings,
        model=FunctionModel(scripted),
        jwt_verifier=None,
    )
    from jwt.algorithms import ECAlgorithm

    from homecare_ai.auth import SupabaseJwtVerifier

    jwk = ECAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    jwk.update({"kid": KID, "alg": "ES256", "use": "sig"})

    sel_engine = create_engine(sel_settings.ai_database_url)
    Base.metadata.create_all(sel_engine)
    sel_engine.dispose()

    with TestClient(app_sel) as client:
        app_sel.state.jwt_verifier = SupabaseJwtVerifier(
            issuer=ISSUER,
            audience=AUDIENCE,
            jwks_url=f"{ISSUER}/.well-known/jwks.json",
            client=httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _: httpx.Response(200, json={"keys": [jwk]})
                )
            ),
        )
        app_sel.state.gateway_http = httpx.AsyncClient(
            base_url="https://gateway.test",
            transport=httpx.MockTransport(gateway_transport),
        )

        conv_id = client.post(
            "/api/v1/ai/conversations",
            headers=_gw_headers(token),
        ).json()["data"]["id"]

        turn1 = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": str(uuid4()),
                "expected_version": 0,
                "message": "Kiểm tra thiết bị của mình",
            },
            headers=_gw_headers(token),
        )
        assert turn1.status_code == 201
        t1_data = turn1.json()["data"]
        assert t1_data["reply_kind"] == "clarification"
        assert t1_data["requested_fields"] == ["device"]
        assert "http_latency_ms" in t1_data["usage"]
        assert len(captured_refs) == 1

        # Unknown/forged selected_ref fails with 422 before advancing version
        bad_sel = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": str(uuid4()),
                "expected_version": 1,
                "message": "Chọn thiết bị lạ",
                "turn_type": "selection",
                "selection_kind": "device",
                "selected_ref": "forged-ref-id",
            },
            headers=_gw_headers(token),
        )
        assert bad_sel.status_code == 422

        # Turn 2 with a fresh per-request ReferenceRegistry resolves Turn 1's device ref cleanly
        turn2 = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": str(uuid4()),
                "expected_version": 1,
                "message": "Chọn thiết bị này",
                "turn_type": "selection",
                "selection_kind": "device",
                "selected_ref": captured_refs[0],
            },
            headers=_gw_headers(token),
        )
        assert turn2.status_code == 201
        t2_data = turn2.json()["data"]
        assert t2_data["reply_kind"] == "answer"
        assert "Daikin" in t2_data["reply"]

        # Duplicate blank+populated X-Organization-Id smuggling must return 403
        smuggled = client.post(
            "/api/v1/ai/conversations",
            headers=[
                ("X-Internal-Gateway-Secret", GW_SECRET),
                ("Authorization", f"Bearer {token}"),
                ("X-Organization-Id", ""),
                ("X-Organization-Id", str(uuid4())),
            ],
        )
        assert smuggled.status_code == 403

        # Malformed X-Correlation-Id is sanitized to a fresh UUID
        bad_corr = client.get("/health", headers={"X-Correlation-Id": "bad\r\nid"})
        assert bad_corr.status_code == 200
        UUID(bad_corr.headers["X-Correlation-Id"])

        # Control turn validation: missing control_action -> 422; valid cancel -> 201
        bad_ctrl = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": str(uuid4()),
                "expected_version": 2,
                "message": "Hủy thao tác",
                "turn_type": "control",
            },
            headers=_gw_headers(token),
        )
        assert bad_ctrl.status_code == 422

        good_ctrl = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": str(uuid4()),
                "expected_version": 2,
                "message": "Hủy yêu cầu hiện tại",
                "turn_type": "control",
                "control_action": "cancel",
            },
            headers=_gw_headers(token),
        )
        assert good_ctrl.status_code == 201

        # 401 from list_addresses when address_id is omitted must propagate 401
        app_sel.state.gateway_http = httpx.AsyncClient(
            base_url="https://gateway.test",
            transport=httpx.MockTransport(lambda _: httpx.Response(401)),
        )
        reauth = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            json={
                "message_id": str(uuid4()),
                "expected_version": 3,
                "message": "Tìm dịch vụ",
            },
            headers=_gw_headers(token),
        )
        assert reauth.status_code == 401


@pytest.mark.asyncio
async def test_delete_busy_conversation_releases_active_quota_and_returns_run_ids(
    tmp_path: Path,
) -> None:
    """Deleting a conversation with a QUEUED/RUNNING turn must settle active_runs back to 0."""
    from homecare_ai.conversation.repository import (
        ConversationStore,
        QuotaReservationRow,
        UserQuotaRow,
    )
    from homecare_ai.database import create_session_factory

    settings = _test_settings(tmp_path)
    engine, sessions = create_session_factory(settings)
    Base.metadata.create_all(engine)
    store = ConversationStore(sessions)
    owner = "customer-delete-busy"
    conv = store.create(owner)
    turn_input = TurnInput(
        message_id=uuid4(),
        expected_version=0,
        message="Kiểm tra máy lạnh giúp tôi",
    )
    claim_status, turn_row = store.enqueue_run(
        owner,
        UUID(conv.id),
        turn_input,
        {},
        daily_token_limit=300_000,
        max_concurrent_runs=2,
    )
    assert claim_status.value == "CLAIMED"
    assert turn_row is not None

    with sessions() as db:
        quota_before = db.get(UserQuotaRow, owner)
        assert quota_before is not None
        assert quota_before.active_runs == 1
        assert quota_before.reserved_tokens > 0

    deleted, active_runs = store.delete_conversation_with_active_runs(
        owner, UUID(conv.id)
    )
    assert deleted is True
    assert active_runs == [UUID(turn_row.id)]

    with sessions() as db:
        quota_after = db.get(UserQuotaRow, owner)
        assert quota_after is not None
        assert quota_after.active_runs == 0
        assert quota_after.reserved_tokens == 0
        assert quota_after.actual_tokens == 0
        remaining_res = db.query(QuotaReservationRow).all()
        assert remaining_res == []

    # Deleting a RUNNING turn (started_at != None) MUST charge estimated tokens (no quota bypass)
    conv_running = store.create(owner)
    running_input = TurnInput(
        message_id=uuid4(),
        expected_version=0,
        message="Chẩn đoán lỗi máy giặt",
    )
    st_r, turn_r = store.enqueue_run(
        owner,
        UUID(conv_running.id),
        running_input,
        {},
        daily_token_limit=300_000,
        max_concurrent_runs=2,
    )
    assert st_r.value == "CLAIMED"
    assert turn_r is not None
    claimed = store.claim_run(UUID(turn_r.id), worker_id="worker-1", lease_seconds=60)
    assert claimed is not None

    del_running, active_running = store.delete_conversation_with_active_runs(
        owner, UUID(conv_running.id)
    )
    assert del_running is True
    assert active_running == [UUID(turn_r.id)]

    with sessions() as db:
        quota_post_running = db.get(UserQuotaRow, owner)
        assert quota_post_running is not None
        assert quota_post_running.active_runs == 0
        assert quota_post_running.reserved_tokens == 0
        assert quota_post_running.actual_tokens > 0
    engine.dispose()
