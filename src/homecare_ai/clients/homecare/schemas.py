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
