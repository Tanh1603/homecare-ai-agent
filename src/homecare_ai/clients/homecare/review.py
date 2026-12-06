"""Fixed service-review eligibility and persisted-review endpoints."""

from typing import Any
from uuid import UUID

from homecare_ai.clients.homecare.client import (
    GatewayResult,
    HomeCareClient,
    parse_object,
)


class ReviewClient:
    def __init__(self, transport: HomeCareClient) -> None:
        self._transport = transport

    async def get_review_eligibility(
        self, booking_id: UUID
    ) -> GatewayResult[dict[str, Any]]:
        return parse_object(
            await self._transport.get(
                f"/api/v1/service-reviews/eligibility/{booking_id}"
            )
        )

    async def get_review_by_booking(
        self, booking_id: UUID
    ) -> GatewayResult[dict[str, Any]]:
        return parse_object(
            await self._transport.get(
                f"/api/v1/service-reviews/by-booking/{booking_id}",
                allow_missing=True,
            )
        )
