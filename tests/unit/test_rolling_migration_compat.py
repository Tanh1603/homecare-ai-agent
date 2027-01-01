"""Expand-Contract Alembic migration 0007 and old/new worker rolling compatibility tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from homecare_ai.config import get_settings
from homecare_ai.conversation.repository import (
    Base,
    ConversationStore,
    TurnRow,
)
from homecare_ai.conversation.schemas import TurnInput


def test_alembic_0007_upgrade_and_downgrade_preserves_timed_out_semantics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "rolling.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("AI_DATABASE_URL", db_url)
    get_settings.cache_clear()
    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    # Upgrade to head (0007)
    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    now_iso = datetime.now(UTC).isoformat()
    conv_id = str(uuid4())
    turn_id = str(uuid4())
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ai_conversations (id, owner_id, pinned, version, busy, created_at, updated_at) "
                "VALUES (:id, 'u1', 0, 1, 0, :now, :now)"
            ),
            {"id": conv_id, "now": now_iso},
        )
        conn.execute(
            text(
                "INSERT INTO ai_turns (id, conversation_id, message_id, version, prompt, usage, status, "
                "lease_epoch, attempt_count, max_attempts, error_code, cancel_requested, created_at) "
                "VALUES (:id, :cid, :mid, 1, 'hi', '{}', 'TIMED_OUT', 2, 1, 3, 'RUN_TIMED_OUT', 0, :now)"
            ),
            {"id": turn_id, "cid": conv_id, "mid": str(uuid4()), "now": now_iso},
        )

    # Downgrade to 0006 MUST map TIMED_OUT -> FAILED and preserve error_code='RUN_TIMED_OUT' in usage JSON
    command.downgrade(cfg, "0006_conv_crud_attachments")

    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT status, usage FROM ai_turns WHERE id = :id"),
            {"id": turn_id},
        ).fetchone()
        assert row is not None
        assert row[0] == "FAILED"
        usage_dict = json.loads(row[1]) if isinstance(row[1], str) else row[1]
        assert usage_dict.get("error_code") == "RUN_TIMED_OUT"

    # Re-upgrade cleanly back to head
    command.upgrade(cfg, "head")
    engine.dispose()
    get_settings.cache_clear()


def test_rolling_deployment_old_new_worker_compatibility() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    store = ConversationStore(sessions)
    conv = store.create("owner-roll")

    # 1. Legacy row written by an old worker (lease_epoch=0, deadline_at=None) is safely claimed & finished by new worker
    _, queued = store.enqueue_run(
        "owner-roll",
        UUID(conv.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Legacy"),
        {"source_text": "Ok"},
    )
    assert queued is not None
    with sessions.begin() as s:
        row = s.get(TurnRow, queued.id)
        assert row is not None
        row.lease_epoch = 0
        row.deadline_at = None

    claimed = store.claim_run(UUID(queued.id), "new-worker", lease_seconds=60)
    assert claimed is not None and claimed.lease_epoch == 1
    assert store.finish_run(
        UUID(queued.id), "new-worker", "Ok", lease_epoch=claimed.lease_epoch
    )

    # 2. Expand phase flag (enable_timed_out_status=False) writes FAILED + RUN_TIMED_OUT instead of TIMED_OUT
    conv2 = store.create("owner-roll")
    _, q2 = store.enqueue_run(
        "owner-roll",
        UUID(conv2.id),
        TurnInput(message_id=uuid4(), expected_version=0, message="Deadline"),
        {"source_text": "Ok"},
    )
    assert q2 is not None
    c2 = store.claim_run(UUID(q2.id), "new-worker", lease_seconds=60)
    assert c2 is not None
    with sessions.begin() as s:
        r2 = s.get(TurnRow, q2.id)
        assert r2 is not None
        r2.deadline_at = datetime.now(UTC) - timedelta(seconds=1)
    assert store.stop_run(
        UUID(q2.id),
        "new-worker",
        timed_out=True,
        lease_epoch=c2.lease_epoch,
        enable_timed_out_status=False,
    )
    assert store.get_run_status(UUID(q2.id)) == "FAILED"
    with sessions() as s:
        r2 = s.get(TurnRow, q2.id)
        assert r2 is not None and r2.error_code == "RUN_TIMED_OUT"
