"""Optional local Ollama proof that deltas originate from native Pydantic AI streaming."""

import os

import pytest

from homecare_ai.agents.model import create_model
from homecare_ai.agents.streaming_reply import stream_verified_reply
from homecare_ai.config import Settings


@pytest.mark.asyncio
async def test_local_model_yields_validated_incremental_text() -> None:
    if os.getenv("AI_TEST_OLLAMA") != "1":
        pytest.skip("Set AI_TEST_OLLAMA=1 with local qwen3.5:9b available")
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        llm_provider="ollama",
        llm_model=os.getenv("AI_TEST_LOCAL_MODEL", "qwen3.5:9b"),
        llm_base_url="http://127.0.0.1:11434/v1",
        llm_timeout_seconds=90,
    )
    source = "Xin chào. Tôi có thể giúp bạn kiểm tra thông tin thiết bị đã lưu trong HomeCare."
    deltas = []
    async for delta in stream_verified_reply(settings, create_model(settings), source):
        deltas.append(delta)
    assert len(deltas) > 1
    assert "".join(deltas) == source
