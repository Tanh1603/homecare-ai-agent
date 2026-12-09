import pytest

from homecare_ai.agents.streaming_reply import validated_text_deltas


@pytest.mark.asyncio
async def test_validated_deltas_arrive_before_completion() -> None:
    async def snapshots():
        yield "Xin "
        yield "Xin chào"

    emitted = []
    async for delta in validated_text_deltas(snapshots(), "Xin chào"):
        emitted.append(delta)
    assert emitted == ["Xin ", "chào"]


@pytest.mark.asyncio
async def test_unsupported_text_never_emits() -> None:
    async def snapshots():
        yield "Xin "
        yield "Xin lỗi, đã hoàn tiền"

    emitted = []
    with pytest.raises(ValueError, match="source"):
        async for delta in validated_text_deltas(snapshots(), "Xin chào"):
            emitted.append(delta)
    assert emitted == ["Xin "]


@pytest.mark.asyncio
async def test_incomplete_model_output_is_rejected() -> None:
    async def snapshots():
        yield "Xin "

    with pytest.raises(ValueError, match="incomplete"):
        async for _ in validated_text_deltas(snapshots(), "Xin chào"):
            pass
