"""Regression tests for P1.1 (multi-image Vision LLM + configurable limit) and P1.2 (private media_id handoff)."""

from __future__ import annotations

import io
import json
from typing import Any
from uuid import uuid4

import httpx
import pytest
from PIL import Image
from pydantic_ai import BinaryContent
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.runtime import run_turn
from homecare_ai.clients.homecare import HomeCareClient, HomeCareClients
from homecare_ai.config import Settings
from homecare_ai.stream import RunHandoff, RunHandoffStore
from homecare_ai.tools.references import ReferenceRegistry
from homecare_ai.worker import _resolve_handoff_images


class _FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}

    async def set(self, key: str, value: bytes, ex: int | None = None) -> None:
        self.data[key] = value

    async def getdel(self, key: str) -> bytes | None:
        return self.data.pop(key, None)

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)


@pytest.mark.asyncio
async def test_handoff_store_keeps_media_ids_without_raw_base64() -> None:
    redis = _FakeRedis()
    store = RunHandoffStore(redis, "test-secret-handoff")  # type: ignore[arg-type]
    run_id = uuid4()
    await store.put(
        run_id,
        RunHandoff(
            access_token="jwt-abc",
            image_content=(b"should-not-be-stored", "image/jpeg"),
            attachment_media_ids=("m-1", "m-2", "m-3"),
        ),
    )
    raw_encrypted = redis.data[store.key(run_id)]
    assert len(raw_encrypted) < 512
    popped = await store.pop(run_id)
    assert popped is not None
    assert popped.access_token == "jwt-abc"
    assert popped.attachment_media_ids == ("m-1", "m-2", "m-3")
    assert popped.image_content is None


@pytest.mark.asyncio
async def test_resolve_handoff_images_enforces_max_count_and_size() -> None:
    jpeg_buf = io.BytesIO()
    Image.new("RGB", (2, 2), (255, 0, 0)).save(jpeg_buf, format="JPEG")
    valid_jpeg = jpeg_buf.getvalue()
    png_buf = io.BytesIO()
    Image.new("RGB", (2, 2), (0, 255, 0)).save(png_buf, format="PNG")
    valid_png = png_buf.getvalue()

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v1/media/m1/read-url":
            assert request.headers.get("authorization") == "Bearer tok-1"
            return httpx.Response(
                200, json={"data": {"readUrl": "/api/v1/media/local/private/m1.jpg"}}
            )
        if path == "/api/v1/media/m2/read-url":
            return httpx.Response(
                200, json={"data": {"readUrl": "/api/v1/media/local/private/m2.png"}}
            )
        if path == "/api/v1/media/m3/read-url":
            return httpx.Response(
                200, json={"data": {"readUrl": "/api/v1/media/local/private/m3.jpg"}}
            )
        if path == "/api/v1/media/local/private/m1.jpg":
            return httpx.Response(
                200,
                content=valid_jpeg,
                headers={"content-type": "image/jpeg"},
            )
        if path == "/api/v1/media/local/private/m2.png":
            return httpx.Response(
                200,
                content=valid_png,
                headers={"content-type": "image/png"},
            )
        if path == "/api/v1/media/local/private/m3.jpg":
            return httpx.Response(
                200, content=b"c" * 200_000, headers={"content-type": "image/jpeg"}
            )
        return httpx.Response(404)

    settings = Settings(ai_max_images_per_turn=2, ai_max_image_bytes=65_536)
    async with httpx.AsyncClient(
        base_url="http://gateway.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        images = await _resolve_handoff_images(
            settings=settings,
            gateway_http=client,
            access_token="tok-1",
            attachment_media_ids=("m1", "m2", "m3"),
            fallback_image=None,
        )
    assert len(images) == 2
    assert images[0][1] == "image/jpeg"
    assert images[1][1] == "image/png"


@pytest.mark.asyncio
async def test_run_turn_passes_all_images_as_binary_content() -> None:
    seen_binary_counts: list[int] = []

    def fake_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if info.output_tools and "primary_intent" in (
            info.output_tools[0].parameters_json_schema.get("properties") or {}
        ):
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="final_result",
                        args={"primary_intent": "diagnosis"},
                    )
                ]
            )
        # Count BinaryContent parts sent to diagnostic specialist
        bin_count = 0
        for msg in messages:
            parts = getattr(msg, "parts", [])
            for part in parts:
                content = getattr(part, "content", None)
                if isinstance(content, list):
                    bin_count += sum(
                        1 for item in content if isinstance(item, BinaryContent)
                    )
        if bin_count > 0:
            seen_binary_counts.append(bin_count)
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="final_result",
                        args=json.dumps(
                            {
                                "status": "ok",
                                "summary": "Đã phân tích 2 ảnh thiết bị.",
                                "device_type": "AC",
                                "observations": [
                                    "Ảnh 1: dàn lạnh bám bụi",
                                    "Ảnh 2: báo lỗi U4",
                                ],
                                "possible_causes": [
                                    "Lỗi giao tiếp dàn nóng và dàn lạnh"
                                ],
                                "safe_next_steps": [
                                    "Ngắt nguồn kiểm tra dây tín hiệu hoặc đặt thợ kiểm tra"
                                ],
                                "evidence_refs": [],
                            }
                        ),
                    )
                ]
            )
        # Orchestrator first calls delegate_diagnostic, then returns final ReplyPlan
        has_tool_return = any(
            getattr(part, "part_kind", "") == "tool-return"
            for msg in messages
            for part in getattr(msg, "parts", [])
        )
        if not has_tool_return:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="delegate_diagnostic",
                        args=json.dumps(
                            {"question": "Phân tích cả 2 ảnh máy lạnh giúp tôi"}
                        ),
                    )
                ]
            )
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name="final_result",
                    args=json.dumps(
                        {
                            "kind": "diagnostic",
                            "customer_note_vi": "Đã phân tích cả 2 ảnh bạn gửi.",
                            "evidence_refs": [],
                            "diagnostic_assessment": {
                                "device_type": "AC",
                                "observations": [
                                    "Ảnh 1: dàn lạnh bám bụi",
                                    "Ảnh 2: báo lỗi U4",
                                ],
                                "possible_causes": [
                                    "Lỗi giao tiếp dàn nóng và dàn lạnh"
                                ],
                                "safe_next_steps": [
                                    "Đặt kỹ thuật viên kiểm tra bo mạch và dây tín hiệu"
                                ],
                            },
                        }
                    ),
                )
            ]
        )

    settings = Settings(ai_max_images_per_turn=3)
    dummy_clients: Any = HomeCareClients(
        HomeCareClient(
            httpx.AsyncClient(base_url="http://gateway.test"),
            read_limit=10,
            headers={"Authorization": "Bearer tok"},
        )
    )
    reads = HomeCareContext(dummy_clients, ReferenceRegistry("cust-1"))
    result = await run_turn(
        settings,
        FunctionModel(fake_model),
        reads,
        "Kiểm tra 2 ảnh máy lạnh này giúp tôi",
        [],
        images=[(b"\xff\xd8\xffimg1", "image/jpeg"), (b"\x89PNGimg2", "image/png")],
    )
    assert not result.failed
    assert seen_binary_counts
    assert all(count == 2 for count in seen_binary_counts)
    assert result.usage.get("image_count") == 2


def test_device_selection_prompt_instructs_tool_call() -> None:
    from homecare_ai.conversation.schemas import TurnInput
    from homecare_ai.conversation.service import _validate_and_format_turn
    from homecare_ai.tools.references import ResourceType

    dummy_clients: Any = HomeCareClients(
        HomeCareClient(httpx.AsyncClient(base_url="http://gateway.test"), read_limit=10)
    )
    refs = ReferenceRegistry("cust-1")
    dev_ref = refs.issue(ResourceType.DEVICE, uuid4())
    reads = HomeCareContext(dummy_clients, refs)
    turn = TurnInput(
        message_id=uuid4(),
        expected_version=1,
        message="[QA-DEMO] Máy lạnh Daikin FTKF25 #7790",
        turn_type="selection",
        selection_kind="device",
        selected_ref=dev_ref,
    )
    formatted = _validate_and_format_turn(turn, turn.message, reads, "cust-1")
    assert f"[selected:device={dev_ref}]" in formatted
    assert "delegate_maintenance" in formatted


@pytest.mark.asyncio
async def test_in_scope_unexpected_model_behavior_does_not_return_out_of_scope_refusal() -> (
    None
):
    from homecare_ai.agents.runtime import (
        IN_SCOPE_FALLBACK_REPLY,
        OUT_OF_SCOPE_REFUSAL_REPLY,
    )

    def broken_model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if info.output_tools and "primary_intent" in (
            info.output_tools[0].parameters_json_schema.get("properties") or {}
        ):
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="final_result",
                        args={"primary_intent": "maintenance"},
                    )
                ]
            )
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name="final_result",
                    args=json.dumps({"kind": "answer", "evidence_refs": []}),
                )
            ]
        )

    settings = Settings()
    dummy_clients: Any = HomeCareClients(
        HomeCareClient(httpx.AsyncClient(base_url="http://gateway.test"), read_limit=10)
    )
    reads = HomeCareContext(dummy_clients, ReferenceRegistry("cust-1"))
    result = await run_turn(
        settings,
        FunctionModel(broken_model),
        reads,
        "[QA-DEMO] Máy lạnh Daikin [selected:device=dev_1]",
        [],
    )
    assert not result.failed
    assert result.reply.kind == "clarification"
    assert result.reply.text == IN_SCOPE_FALLBACK_REPLY
    assert result.reply.text != OUT_OF_SCOPE_REFUSAL_REPLY
