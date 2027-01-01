"""Composed ConversationStore facade over Layer 5 split persistence aggregates.

Preserves all public imports and the canonical lock order:
ai_conversations -> ai_turns -> ai_quota_reservations -> ai_user_quotas.
"""

from sqlalchemy.orm import Session, sessionmaker

from homecare_ai.persistence.conversation_repo import ConversationRepo, _auto_title
from homecare_ai.persistence.models import (
    ACTIVE_RUN_STATUSES,
    DEFAULT_TURN_LEASE_SECONDS,
    MAX_REPLY_CHARS,
    RESERVED_TOKENS_PER_ACTIVE_RUN,
    TERMINAL_RUN_STATUSES,
    Base,
    ClaimStatus,
    ConversationRow,
    QuotaExceededError,
    QuotaReservationRow,
    RunOutboxRow,
    StudyTelemetryRow,
    TurnRow,
    UserQuotaRow,
    _as_utc,
    _vn_date_str,
    _vn_day_start_utc,
    bound_reply,
    turn_fingerprint,
)
from homecare_ai.persistence.quota_repo import (
    QuotaRepo,
    _evaluate_user_quota,
    _int_metric,
    _lock_or_create_user_quota,
    _settle_locked_reservation,
    _settle_quota_reservation,
)
from homecare_ai.persistence.run_lifecycle_repo import (
    RunLifecycleRepo,
    _can_start_new_task,
    _enrich_usage,
    _matches_replay,
)


class ConversationStore(ConversationRepo, RunLifecycleRepo, QuotaRepo):
    """Unified owner-scoped store composing conversation, run-lifecycle, and quota aggregates."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions


__all__ = [
    "ACTIVE_RUN_STATUSES",
    "DEFAULT_TURN_LEASE_SECONDS",
    "MAX_REPLY_CHARS",
    "RESERVED_TOKENS_PER_ACTIVE_RUN",
    "TERMINAL_RUN_STATUSES",
    "Base",
    "ClaimStatus",
    "ConversationRepo",
    "ConversationRow",
    "ConversationStore",
    "QuotaExceededError",
    "QuotaRepo",
    "QuotaReservationRow",
    "RunLifecycleRepo",
    "RunOutboxRow",
    "StudyTelemetryRow",
    "TurnRow",
    "UserQuotaRow",
    "_as_utc",
    "_auto_title",
    "_can_start_new_task",
    "_enrich_usage",
    "_evaluate_user_quota",
    "_int_metric",
    "_lock_or_create_user_quota",
    "_matches_replay",
    "_settle_locked_reservation",
    "_settle_quota_reservation",
    "_vn_date_str",
    "_vn_day_start_utc",
    "bound_reply",
    "turn_fingerprint",
]
