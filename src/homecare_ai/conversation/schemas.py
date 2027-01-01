"""Validated conversation and envelope payloads matching HomeCare API conventions."""

from datetime import UTC, datetime
from typing import Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

StudyCondition = Literal["MANUAL", "AI_ASSISTED"]
StudyEventType = Literal[
    "task_started",
    "screen_viewed",
    "user_action",
    "ai_message_sent",
    "clarification_selected",
    "ai_response_completed",
    "in_chat_action_confirmed",
    "in_chat_action_completed",
    "in_chat_action_failed",
    "native_handoff_opened",
    "native_handoff_returned",
    "booking_submitted",
    "domain_outcome_verified",
    "task_finished",
    "task_failed",
]
_ALLOWED_TELEMETRY_KEYS = {
    "action_type",
    "selection_kind",
    "response_kind",
    "ui_block_count",
    "card_type",
    "source_screen",
    "target_screen",
    "handoff_target",
    "error_category",
    "retry_count",
}
T = TypeVar("T")
MAX_AI_IMAGES_PER_TURN = 10


class TurnAttachment(BaseModel):
    """Persisted media metadata for user-attached images in a conversation turn (no raw base64)."""

    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=1000)
    media_id: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, max_length=160)
    mime_type: Literal["image/jpeg", "image/png", "image/webp"] | None = None

    @model_validator(mode="after")
    def validate_url(self) -> "TurnAttachment":
        trimmed = self.url.strip()
        if not (
            trimmed.startswith(
                ("https://", "http://", "/api/v1/media/", "/api/gateway/media/")
            )
        ):
            raise ValueError("attachment url must be an HTTP(S) or HomeCare media URL")
        self.url = trimmed
        return self


class ConversationUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=120)
    pinned: bool | None = None


class TurnInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: UUID
    expected_version: int = Field(ge=0)
    message: str = Field(min_length=1, max_length=4000)
    address_id: UUID | None = None
    new_task: bool = False
    retry_failed: bool = False
    turn_type: Literal["text", "selection", "control"] = "text"
    selection_kind: (
        Literal["device", "no_device", "service", "provider", "saved_address"] | None
    ) = None
    selected_ref: str | None = Field(default=None, max_length=128)
    control_action: Literal["cancel", "edit"] | None = None
    image_base64: str | None = Field(default=None, max_length=7_000_000)
    image_mime_type: Literal["image/jpeg", "image/png", "image/webp"] | None = None
    attachments: list[TurnAttachment] = Field(
        default_factory=list, max_length=MAX_AI_IMAGES_PER_TURN
    )

    @model_validator(mode="after")
    def validate_turn_variant(self) -> "TurnInput":
        if self.turn_type == "control":
            if self.control_action not in {"cancel", "edit"}:
                raise ValueError("control_action must be cancel or edit")
        elif self.turn_type == "selection":
            if self.selection_kind is None:
                raise ValueError("selection_kind is required for selection turns")
            if self.selection_kind == "saved_address" and self.address_id is None:
                raise ValueError("address_id is required for saved_address selection")
            if self.selection_kind in {"device", "service", "provider"} and not (
                self.selected_ref and self.selected_ref.strip()
            ):
                raise ValueError("selected_ref is required for resource selection")
        return self


class DiagnosticSource(BaseModel):
    """Grounded external technical citation verified server-side from actual search results."""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=8, max_length=1000)
    publisher: str | None = Field(default=None, max_length=120)
    excerpt: str | None = Field(default=None, max_length=400)
    retrieved_at: str | None = Field(default=None, max_length=64)
    applicable_models: str | None = Field(default=None, max_length=120)
    official_source: bool = False

    @model_validator(mode="after")
    def validate_safe_url(self) -> "DiagnosticSource":
        trimmed = self.url.strip()
        if not trimmed.lower().startswith(("https://", "http://")):
            raise ValueError("source url must use http or https scheme")
        self.url = trimmed
        return self


class UiBlock(BaseModel):
    """Bounded, backend-validated native UI block derived strictly from verified tool evidence."""

    type: Literal[
        "device_choice",
        "service_card",
        "product_card",
        "warranty_card",
        "maintenance_card",
        "maintenance_action",
        "maintenance_plan",
        "diagnostic_card",
        "booking_card",
        "order_card",
        "quotation_card",
        "saved_address_choice",
        "quick_replies",
    ]
    selection_ref: str | None = None
    resource_id: UUID | None = None
    request_id: UUID | None = None
    provider_id: UUID | None = None
    device_id: UUID | None = None
    action: (
        Literal["set_maintenance_reminder", "create_maintenance_schedule"] | None
    ) = None
    device_label: str | None = None
    current_enabled: bool | None = None
    desired_enabled: bool | None = None
    reminder_lead_time_days: int | None = None
    requires_confirmation: bool | None = None
    observations: list[str] | None = None
    possible_causes: list[str] | None = None
    uncertainty: str | None = None
    safety_status: str | None = None
    missing_information: list[str] | None = None
    recommended_next_step: str | None = None
    sources: list[DiagnosticSource] | None = None
    title: str
    subtitle: str | None = None
    category: str | None = None
    status: str | None = None
    price_type: str | None = None
    price_vnd: int | None = None
    inspection_fee: int | None = None
    rating_avg: float | None = None
    review_count: int | None = None
    duration_minutes: int | None = None
    available_qty: int | None = None
    installable: bool | None = None
    due_on: str | None = None
    ends_on: str | None = None
    cadence_months: int | None = None
    scheduled_start: str | None = None
    coverage_matched: bool | None = None
    bookable: bool | None = None
    slot_verified: bool | None = None
    badge_variant: (
        Literal["default", "secondary", "outline", "success", "warning", "destructive"]
        | None
    ) = None
    items: list[str] | None = None


class ConversationView(BaseModel):
    id: UUID
    version: int
    busy: bool
    title: str | None = None
    pinned: bool = False
    preview: str | None = None
    active_run_id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TurnView(BaseModel):
    run_id: UUID
    message_id: UUID
    version: int
    reply: str | None = None
    lead_text: str | None = None
    reply_kind: str | None = None
    requested_fields: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    ui_blocks: list[UiBlock] = Field(default_factory=list)
    usage: dict[str, int | float | str] = Field(default_factory=dict)
    status: Literal[
        "QUEUED",
        "RUNNING",
        "STREAMING",
        "COMPLETED",
        "FAILED",
        "CANCELLED",
        "TIMED_OUT",
    ]
    replayed: bool = Field(default=False, exclude=True)


class MessageTurnView(BaseModel):
    """Client-visible conversation turn for history restoration (never exposes internal prompts/tool state)."""

    run_id: UUID
    message_id: UUID
    version: int
    prompt: str
    attachments: list[TurnAttachment] = Field(default_factory=list)
    reply: str | None = None
    lead_text: str | None = None
    reply_kind: str | None = None
    requested_fields: list[str] = Field(default_factory=list)
    ui_blocks: list[UiBlock] = Field(default_factory=list)
    status: Literal[
        "QUEUED",
        "RUNNING",
        "STREAMING",
        "COMPLETED",
        "FAILED",
        "CANCELLED",
        "TIMED_OUT",
    ]
    created_at: datetime
    completed_at: datetime | None = None


class ConversationMessagesView(BaseModel):
    conversation_id: UUID
    version: int
    busy: bool
    active_run_id: UUID | None = None
    items: list[MessageTurnView] = Field(default_factory=list)
    has_more: bool = False


class StudyTelemetryEventInput(BaseModel):
    """Privacy-safe usability study event (MANUAL vs AI_ASSISTED; never logs PII or credentials)."""

    model_config = ConfigDict(extra="forbid")
    event_type: StudyEventType
    study_condition: StudyCondition
    study_session_id: str = Field(min_length=1, max_length=64)
    task_code: str = Field(min_length=1, max_length=64)
    screen_name: str | None = Field(default=None, max_length=100)
    action_name: str | None = Field(default=None, max_length=100)
    conversation_id: UUID | None = None
    run_id: UUID | None = None
    duration_ms: int | None = Field(default=None, ge=0, le=86_400_000)
    success: bool | None = None
    client_timestamp_ms: int | None = Field(default=None, ge=0)
    metadata: dict[str, str | int | float | bool] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_metadata_privacy(self) -> "StudyTelemetryEventInput":
        if len(self.metadata) > 12:
            raise ValueError("metadata supports at most 12 keys")
        for key, value in self.metadata.items():
            if key not in _ALLOWED_TELEMETRY_KEYS:
                raise ValueError(f"metadata key '{key}' is not in the study allowlist")
            if isinstance(value, str) and len(value) > 120:
                raise ValueError(f"metadata value for '{key}' exceeds 120 characters")
        return self


class StudyTelemetryBatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[StudyTelemetryEventInput] = Field(min_length=1, max_length=50)


class StudyTelemetryAck(BaseModel):
    accepted: int


class ApiEnvelope[T](BaseModel):
    """Standard HomeCare API envelope aligned with Java ApiResponse<T>."""

    success: bool
    code: int
    errorCode: str | None = None
    message: str
    data: T | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    traceId: str | None = None
