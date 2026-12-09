"""Validated conversation and envelope payloads matching HomeCare API conventions."""

from datetime import UTC, datetime
from typing import Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Condition = Literal["B", "C", "D"]
T = TypeVar("T")


class TurnInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: UUID
    expected_version: int = Field(ge=0)
    message: str = Field(min_length=1, max_length=4000)
    address_id: UUID | None = None
    new_task: bool = False
    turn_type: Literal["text", "selection", "control"] = "text"
    selection_kind: (
        Literal["device", "no_device", "service", "provider", "saved_address"] | None
    ) = None
    selected_ref: str | None = Field(default=None, max_length=128)
    control_action: Literal["cancel", "edit"] | None = None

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


class ConversationView(BaseModel):
    id: UUID
    condition: Condition
    version: int
    busy: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TurnView(BaseModel):
    run_id: UUID
    message_id: UUID
    version: int
    reply: str | None = None
    reply_kind: str | None = None
    requested_fields: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    usage: dict[str, int | str] = Field(default_factory=dict)
    status: Literal[
        "QUEUED", "RUNNING", "STREAMING", "COMPLETED", "FAILED", "CANCELLED"
    ]
    replayed: bool = Field(default=False, exclude=True)


class ApiEnvelope[T](BaseModel):
    """Standard HomeCare API envelope aligned with Java ApiResponse<T>."""

    success: bool
    code: int
    errorCode: str | None = None
    message: str
    data: T | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    traceId: str | None = None
