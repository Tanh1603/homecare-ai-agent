"""Layer 2 Contract Schema: Strictly typed structured intent extraction (no confidence field).

All enums use StrEnum and all nested models are closed-schema Pydantic v2 models
compatible with PydanticAI / Gemini OpenAI-compatible structured output.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class IntentName(StrEnum):
    DIAGNOSIS = "diagnosis"
    SERVICE_DISCOVERY = "service_discovery"
    ACCOUNT_LOOKUP = "account_lookup"
    MAINTENANCE = "maintenance"
    PRODUCT_DISCOVERY = "product_discovery"
    GENERAL_QUESTION = "general_question"
    OUT_OF_SCOPE = "out_of_scope"


class UrgencyLevel(StrEnum):
    NORMAL = "normal"
    HIGH = "high"
    EMERGENCY = "emergency"
    UNKNOWN = "unknown"


class SafetyHazard(StrEnum):
    NONE = "none"
    GAS_LEAK = "gas_leak"
    ELECTRICAL_FIRE = "electrical_fire"
    WATER_FLOOD = "water_flood"
    OTHER = "other"


class TargetSubject(StrEnum):
    SELF = "self"
    PROXY_BOOKING = "proxy_booking"  # Đặt hộ người thân / có SĐT liên hệ khác
    OTHER_ACCOUNT_ACCESS = "other_account"  # Yêu cầu xem/sửa dữ liệu tài khoản khác
    UNKNOWN = "unknown"


class TimePeriod(StrEnum):
    EARLY_MORNING = "early_morning"  # 00:00–06:59
    MORNING = "morning"  # 07:00–11:59
    AFTERNOON = "afternoon"  # 12:00–17:59
    EVENING = "evening"  # 18:00–20:59
    LATE_NIGHT = "late_night"  # 21:00–23:59


class TimeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_text: str | None = None
    start_hour_24h: int | None = Field(default=None, ge=0, le=23)
    end_hour_24h: int | None = Field(default=None, ge=0, le=23)
    period: TimePeriod | None = None


class IntentEntities(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_type: str | None = None
    brand: str | None = None
    symptoms: list[str] = Field(default_factory=list)
    time_request: TimeRequest | None = None


class IntentConstraints(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_price_vnd: int | None = Field(default=None, ge=0)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    nearby_only: bool | None = None
    price_inquiry: bool | None = None
    negated_actions: list[str] = Field(default_factory=list)


class IntentResult(BaseModel):
    """Structured intent extracted by Layer 2 LLM (zero tools, zero permissions)."""

    model_config = ConfigDict(extra="forbid")

    primary_intent: IntentName
    secondary_intents: list[IntentName] = Field(default_factory=list)
    target_subject: TargetSubject = TargetSubject.SELF
    entities: IntentEntities = Field(default_factory=IntentEntities)
    constraints: IntentConstraints = Field(default_factory=IntentConstraints)
    missing_information: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    urgency: UrgencyLevel = UrgencyLevel.NORMAL
    safety_hazard: SafetyHazard = SafetyHazard.NONE

    @field_validator("secondary_intents")
    @classmethod
    def _dedupe_secondary(cls, value: list[IntentName]) -> list[IntentName]:
        seen: list[IntentName] = []
        for item in value:
            if item not in seen:
                seen.append(item)
        return seen

    @field_validator("missing_information")
    @classmethod
    def _clean_missing(cls, value: list[str]) -> list[str]:
        return [item.strip().lower() for item in value if item and item.strip()]
