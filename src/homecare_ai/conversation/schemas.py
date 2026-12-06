"""Validated conversation and turn payloads independent of HTTP identity."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Condition = Literal["B", "C", "D"]


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    condition: Condition


class TurnInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: UUID
    expected_version: int = Field(ge=0)
    message: str = Field(min_length=1, max_length=4000)


class ConversationView(BaseModel):
    id: UUID
    condition: Condition
    version: int
    busy: bool


class TurnView(BaseModel):
    message_id: UUID
    version: int
    reply: str | None = None
    usage: dict[str, int | str] = Field(default_factory=dict)
    status: Literal["RUNNING", "COMPLETED", "FAILED"]
