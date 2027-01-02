"""Validated JSON shapes shared by fixed HomeCare REST clients."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PageMetadata(BaseModel):
    model_config = ConfigDict(extra="ignore")

    page: int = Field(ge=1)
    size: int = Field(ge=1)
    totalItems: int = Field(ge=0)
    totalPages: int = Field(ge=0)


class PageData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[dict[str, Any]]
    pagination: PageMetadata


class OperatingBounds(BaseModel):
    model_config = ConfigDict(extra="ignore")

    earliestStart: str
    latestEnd: str


class RequestedWindowStatus(BaseModel):
    model_config = ConfigDict(extra="ignore")

    startsAt: str
    endsAt: str
    available: bool
    reason: str


class SuggestedWindow(BaseModel):
    model_config = ConfigDict(extra="ignore")

    startsAt: str
    endsAt: str


class ServiceAvailabilityResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    serviceId: str
    providerId: str
    timezone: str = "Asia/Ho_Chi_Minh"
    date: str
    coverageMatched: bool
    durationMinutes: int = 60
    operatingBounds: OperatingBounds | None = None
    requestedWindow: RequestedWindowStatus | None = None
    suggestedWindows: list[SuggestedWindow] = Field(default_factory=list)
