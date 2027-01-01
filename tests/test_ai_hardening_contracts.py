"""Regression tests for conversation history API, validated UI blocks, and tool rating fields."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic_ai.models.test import TestModel
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from homecare_ai.agents.outputs import build_ui_blocks
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.config import Settings
from homecare_ai.conversation.api import router as ai_router
from homecare_ai.conversation.repository import Base, ConversationStore
from homecare_ai.conversation.schemas import TurnInput
from homecare_ai.conversation.service import ConversationService
from homecare_ai.tools.evidence import ReadResult
from homecare_ai.tools.references import ReferenceRegistry, ResourceType


class _FakeVerifier:
    def __init__(self, subject: str) -> None:
        self._subject = subject

    async def verify(self, token: str):
        from homecare_ai.auth import AuthenticatedActor

        subj = token if token.startswith("user-") else self._subject
        return AuthenticatedActor(
            subject=subj,
            roles=frozenset({"CUSTOMER"}),
            permissions=frozenset(),
            access_token=token,
        )


def _make_store() -> ConversationStore:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return ConversationStore(sessionmaker(bind=engine, expire_on_commit=False))


def test_build_ui_blocks_validates_actor_refs_and_never_fabricates_ratings() -> None:
    actor = "user-1"
    registry = ReferenceRegistry(actor)
    device_id = uuid4()
    offering_id = uuid4()
    provider_id = uuid4()
    product_id = uuid4()
    booking_id = uuid4()

    dev_ref = registry.issue(ResourceType.DEVICE, device_id)
    off_ref = registry.issue(ResourceType.OFFERING, offering_id)
    prov_ref = registry.issue(ResourceType.PROVIDER, provider_id)
    prod_ref = registry.issue(ResourceType.PRODUCT, product_id)
    book_ref = registry.issue(ResourceType.BOOKING, booking_id)

    evidence = {
        "ev-dev": ReadResult(
            ReadStatus.OK,
            "devices",
            (
                {
                    "ref": dev_ref,
                    "name": "Máy lạnh phòng khách",
                    "brand": "Daikin",
                    "model": "Inverter",
                    "deviceType": "AIR_CONDITIONER",
                    "status": "ACTIVE",
                },
            ),
        ),
        "ev-svc": ReadResult(
            ReadStatus.OK,
            "services",
            (
                {
                    "ref": off_ref,
                    "providerRef": prov_ref,
                    "name": "Vệ sinh máy lạnh",
                    "providerName": "Đơn vị điện lạnh",
                    "category": "AC_CLEANING",
                    "priceType": "FIXED",
                    "fixedPriceVnd": 150000,
                    "providerRatingAvg": 4.8,
                    "providerReviewCount": 120,
                    "durationMinutes": 60,
                },
            ),
        ),
        "ev-prod": ReadResult(
            ReadStatus.OK,
            "products",
            (
                {
                    "ref": prod_ref,
                    "name": "Remote máy lạnh",
                    "merchantName": "Linh kiện điện lạnh",
                    "category": "PART",
                    "unitPrice": 180000,
                    "availableQty": 5,
                    "installable": False,
                    "ratingAvg": 5.0,
                    "reviewCount": 0,  # Zero reviews -> rating_avg must be None
                },
            ),
        ),
        "ev-book": ReadResult(
            ReadStatus.OK,
            "bookings",
            (
                {
                    "ref": book_ref,
                    "serviceName": "Sửa máy giặt",
                    "providerName": "HomeCare Pro",
                    "status": "ASSIGNED",
                    "quotedPrice": 320000,
                    "preferredStart": "2026-12-16T09:00:00Z",
                },
            ),
        ),
    }

    blocks = build_ui_blocks(
        ["ev-dev", "ev-svc", "ev-prod", "ev-book"], evidence, registry, actor
    )
    assert [b["type"] for b in blocks] == [
        "device_choice",
        "service_card",
        "product_card",
        "booking_card",
    ]
    assert blocks[0]["resource_id"] == str(device_id)
    assert blocks[0]["selection_ref"] == dev_ref
    assert blocks[1]["resource_id"] == str(offering_id)
    assert blocks[1]["provider_id"] == str(provider_id)
    assert blocks[1]["rating_avg"] == pytest.approx(4.8)
    assert blocks[1]["review_count"] == 120
    assert blocks[2]["rating_avg"] is None
    assert blocks[2]["review_count"] == 0
    assert blocks[3]["resource_id"] == str(booking_id)

    # Foreign actor cannot resolve resource_id even with same evidence refs
    foreign_blocks = build_ui_blocks(["ev-dev"], evidence, registry, "user-other")
    assert foreign_blocks[0]["resource_id"] is None


def test_conversation_history_endpoint_pagination_preview_and_owner_isolation() -> None:
    store = _make_store()
    conv = store.create("user-a")
    conv_id = UUID(conv.id)

    turn1 = TurnInput(
        message_id=uuid4(),
        expected_version=0,
        message="Kiểm tra bảo hành máy lạnh nhà tôi",
    )
    _, row1 = store.enqueue_run(
        "user-a",
        conv_id,
        turn1,
        {
            "source_text": "Máy lạnh Daikin còn bảo hành đến 2027-06-01.",
            "reply_kind": "answer",
            "requested_fields": [],
            "evidence_refs": ["ev-1"],
            "ui_blocks": [
                {
                    "type": "warranty_card",
                    "title": "Bảo hành hãng",
                    "status": "ACTIVE",
                    "ends_on": "2027-06-01",
                }
            ],
            "usage": {"requests": 1},
            "message_history": [{"kind": "request", "parts": []}],
        },
    )
    assert row1 is not None
    claimed1 = store.claim_run(UUID(row1.id), "w-1", 60)
    assert claimed1 is not None
    assert store.finish_run(
        UUID(row1.id),
        "w-1",
        "Máy lạnh Daikin còn bảo hành đến 2027-06-01.",
        lease_epoch=claimed1.lease_epoch,
    )

    # Queue second active run (not yet completed)
    turn2 = TurnInput(
        message_id=uuid4(), expected_version=1, message="Tìm dịch vụ vệ sinh máy lạnh"
    )
    _, row2 = store.enqueue_run(
        "user-a",
        conv_id,
        turn2,
        {"source_text": "Dịch vụ vệ sinh", "reply_kind": "answer", "ui_blocks": []},
    )
    assert row2 is not None

    settings_kwargs: dict[str, Any] = {
        "_env_file": None,
        "ai_gateway_secret": "test-secret",
    }
    settings = Settings(**settings_kwargs)
    app = FastAPI()
    app.include_router(ai_router)
    app.state.settings = settings
    app.state.jwt_verifier = _FakeVerifier("user-a")
    app.state.conversation_service = ConversationService(settings, TestModel(), store)

    headers_a = {
        "X-Internal-Gateway-Secret": "test-secret",
        "Authorization": "Bearer user-a",
    }
    headers_b = {
        "X-Internal-Gateway-Secret": "test-secret",
        "Authorization": "Bearer user-b",
    }

    async def _exercise() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            # Conversation list includes deterministic preview and active_run_id
            listed = await client.get("/api/v1/ai/conversations", headers=headers_a)
            assert listed.status_code == 200
            convs = listed.json()["data"]
            assert len(convs) == 1
            assert convs[0]["preview"] == "Kiểm tra bảo hành máy lạnh nhà tôi"
            assert convs[0]["active_run_id"] == row2.id

            # Owner gets paginated ascending messages with ui_blocks and no internal leaks
            hist = await client.get(
                f"/api/v1/ai/conversations/{conv_id}/messages?limit=1",
                headers=headers_a,
            )
            assert hist.status_code == 200
            body = hist.json()["data"]
            assert body["has_more"] is True
            assert body["active_run_id"] == row2.id
            assert len(body["items"]) == 1
            assert body["items"][0]["version"] == 2
            assert "prepared_context" not in body["items"][0]
            assert "message_history" not in body["items"][0]

            older = await client.get(
                f"/api/v1/ai/conversations/{conv_id}/messages?limit=10&before_version=2",
                headers=headers_a,
            )
            assert older.status_code == 200
            older_body = older.json()["data"]
            assert older_body["has_more"] is False
            assert len(older_body["items"]) == 1
            assert older_body["items"][0]["version"] == 1
            assert older_body["items"][0]["ui_blocks"][0]["type"] == "warranty_card"

            # Cross-customer access returns 404
            denied = await client.get(
                f"/api/v1/ai/conversations/{conv_id}/messages", headers=headers_b
            )
            assert denied.status_code == 404

    asyncio.run(_exercise())
