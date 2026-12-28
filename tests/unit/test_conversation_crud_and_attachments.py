"""Regression tests for AI conversation CRUD (pin, rename, search, delete) and persisted image attachments."""

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from homecare_ai.conversation.repository import Base, ConversationStore
from homecare_ai.conversation.schemas import (
    MAX_AI_IMAGES_PER_TURN,
    TurnAttachment,
    TurnInput,
)


def _make_store(tmp_path: Path) -> ConversationStore:
    engine = create_engine(f"sqlite:///{tmp_path / 'ai_crud.db'}")
    Base.metadata.create_all(engine)
    return ConversationStore(sessionmaker(bind=engine))


def test_turn_attachments_enforces_max_images_limit() -> None:
    att = TurnAttachment(
        url="https://cdn.example/img.jpg",
        media_id="m1",
        name="ac.jpg",
        mime_type="image/jpeg",
    )
    ok = TurnInput(
        message_id=uuid4(),
        expected_version=0,
        message="Kiểm tra ảnh máy lạnh",
        attachments=[att] * MAX_AI_IMAGES_PER_TURN,
    )
    assert len(ok.attachments) == MAX_AI_IMAGES_PER_TURN

    with pytest.raises(ValidationError):
        TurnInput(
            message_id=uuid4(),
            expected_version=0,
            message="Quá số ảnh tối đa",
            attachments=[att] * (MAX_AI_IMAGES_PER_TURN + 1),
        )


def test_conversation_auto_title_pin_rename_search_delete_and_attachments(
    tmp_path: Path,
) -> None:
    store = _make_store(tmp_path)
    c1 = store.create("cust-1")
    c2 = store.create("cust-1")
    other = store.create("cust-2")

    # Auto-title from first prompt + persisted image attachments on TurnRow
    turn_in = TurnInput(
        message_id=uuid4(),
        expected_version=0,
        message="Máy lạnh Daikin phòng ngủ báo lỗi U4 và không mát",
        attachments=[
            TurnAttachment(
                url="/api/v1/media/abc-123/content",
                media_id="abc-123",
                name="daikin-u4.jpg",
                mime_type="image/jpeg",
            )
        ],
    )
    status, claimed = store.enqueue_run(
        "cust-1", UUID(c1.id), turn_in, {"pending": True}
    )
    assert status.value == "CLAIMED"
    assert claimed is not None
    assert claimed.attachments and claimed.attachments[0]["media_id"] == "abc-123"

    reloaded_c1 = store.get("cust-1", UUID(c1.id))
    assert reloaded_c1 is not None
    assert reloaded_c1.title == "Máy lạnh Daikin phòng ngủ báo lỗi U4 và không mát"

    # Pin c1 and verify it sorts ahead of newer c2
    updated = store.update_conversation("cust-1", UUID(c1.id), pinned=True)
    assert updated is not None and updated.pinned is True
    listed = store.list_by_owner("cust-1", 20)
    assert [r.id for r in listed] == [c1.id, c2.id]

    # Manual rename
    renamed = store.update_conversation(
        "cust-1", UUID(c1.id), title="Sửa máy lạnh phòng ngủ", update_title=True
    )
    assert renamed is not None and renamed.title == "Sửa máy lạnh phòng ngủ"

    # Search by title and by prompt content
    assert [r.id for r in store.list_by_owner("cust-1", 20, q="phòng ngủ")] == [c1.id]
    assert [r.id for r in store.list_by_owner("cust-1", 20, q="U4")] == [c1.id]
    assert store.list_by_owner("cust-1", 20, q="không tồn tại") == []

    # Cross-owner isolation on update & delete
    assert store.update_conversation("cust-2", UUID(c1.id), pinned=False) is None
    assert store.delete_conversation("cust-2", UUID(c1.id)) is False

    # Owner delete cascades cleanly
    assert store.delete_conversation("cust-1", UUID(c1.id)) is True
    assert store.get("cust-1", UUID(c1.id)) is None
    assert store.get("cust-2", UUID(other.id)) is not None
