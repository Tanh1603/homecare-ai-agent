"""Regression tests for LLM history compaction and friendly UsageLimitExceeded fallback."""

import pytest
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.models.test import TestModel

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.runtime import (
    CONVERSATION_TOO_LONG_REPLY,
    compact_history_messages,
    run_turn,
)
from homecare_ai.clients.homecare import HomeCareClient, HomeCareClients
from homecare_ai.config import Settings
from homecare_ai.tools.references import ReferenceRegistry


def test_compact_history_strips_tool_payloads_and_caps_recent_turns() -> None:
    raw_history = []
    for idx in range(12):
        raw_history.extend(
            [
                {
                    "kind": "request",
                    "parts": [
                        {"part_kind": "system-prompt", "content": "internal system"},
                        {"part_kind": "user-prompt", "content": f"User turn {idx}"},
                    ],
                },
                {
                    "kind": "response",
                    "parts": [
                        {
                            "part_kind": "tool-call",
                            "tool_name": "search_services",
                            "args": {"q": "ac"},
                            "tool_call_id": f"call-{idx}",
                        }
                    ],
                },
                {
                    "kind": "request",
                    "parts": [
                        {
                            "part_kind": "tool-return",
                            "tool_name": "search_services",
                            "content": {"items": [{"id": i} for i in range(20)]},
                            "tool_call_id": f"call-{idx}",
                        }
                    ],
                },
                {
                    "kind": "response",
                    "parts": [
                        {
                            "part_kind": "text",
                            "content": f"Assistant reply {idx} " + ("x" * 2000),
                        }
                    ],
                },
            ]
        )

    compacted = compact_history_messages(
        raw_history, max_turns=6, max_chars_per_part=300
    )
    assert len(compacted) == 12  # 6 user + 6 assistant messages
    # Must validate cleanly with Pydantic AI ModelMessagesTypeAdapter
    validated = ModelMessagesTypeAdapter.validate_python(compacted)
    assert len(validated) == 12

    for msg in compacted:
        for part in msg["parts"]:
            assert part["part_kind"] in {"user-prompt", "text"}
            assert len(part["content"]) <= 300

    # Keeps the most recent turns (6..11), drops oldest (0..5)
    assert compacted[0]["parts"][0]["content"] == "User turn 6"
    assert compacted[-2]["parts"][0]["content"] == "User turn 11"


@pytest.mark.asyncio
async def test_usage_limit_exceeded_returns_friendly_vietnamese_reply() -> None:
    import httpx

    settings = Settings(
        llm_provider="ollama",
        llm_model="test",
        agent_total_token_limit=100000,
    )

    async def _empty_transport(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"success": True, "data": {"items": []}})

    async with httpx.AsyncClient(
        base_url="https://gateway.test",
        transport=httpx.MockTransport(_empty_transport),
    ) as client:
        reads = HomeCareContext(
            HomeCareClients(HomeCareClient(client)),
            ReferenceRegistry("cust-1"),
        )
        # Force prior_usage to exhaust budget so run_turn raises UsageLimitExceeded
        result = await run_turn(
            settings,
            TestModel(),
            reads,
            "Tìm dịch vụ gần chỗ tôi",
            [],
            prior_usage={"total_tokens": 100000},
        )

    assert result.failed is True
    assert result.usage.get("error_type") == UsageLimitExceeded.__name__
    assert result.reply.text == CONVERSATION_TOO_LONG_REPLY
    assert "UsageLimitExceeded" not in result.reply.text


def test_thirty_turn_conversation_with_tools_and_images_stays_within_char_budget() -> (
    None
):
    raw_history: list[dict[str, object]] = []
    for idx in range(30):
        raw_history.append(
            {
                "kind": "request",
                "parts": [
                    {
                        "part_kind": "user-prompt",
                        "content": [
                            {
                                "kind": "binary",
                                "media_type": "image/jpeg",
                                "data": "AA" * 5000,
                            },
                            f"Lượt {idx}: Máy lạnh phòng khách mã Daikin FTKF25 chảy nước "
                            + ("x" * 900),
                        ],
                    }
                ],
            }
        )
        raw_history.append(
            {
                "kind": "response",
                "parts": [
                    {
                        "part_kind": "tool-call",
                        "tool_name": "check_warranty",
                        "args": "{}",
                    },
                    {
                        "part_kind": "tool-return",
                        "content": '{"raw_blob": "' + ("Z" * 8000) + '"}',
                    },
                    {
                        "part_kind": "text",
                        "content": f"Phản hồi lượt {idx}: Bảo hành còn hiệu lực cho Daikin FTKF25 "
                        + ("y" * 900),
                    },
                ],
            }
        )

    compacted = compact_history_messages(
        raw_history, max_turns=8, max_chars_per_part=1200, max_total_chars=6000
    )
    assert len(compacted) >= 2
    serialized = str(compacted)
    assert "tool-call" not in serialized
    assert "tool-return" not in serialized
    assert "raw_blob" not in serialized
    assert "Lượt 29:" in serialized
    assert "Phản hồi lượt 29:" in serialized
    # Total characters across all retained parts must stay within the fixed budget.
    total_chars = sum(
        sum(
            len(item) if isinstance(item, str) else len(str(item))
            for item in (
                p["content"] if isinstance(p["content"], list) else [p["content"]]
            )
        )
        for m in compacted
        for p in m["parts"]
    )
    assert total_chars <= 6000
