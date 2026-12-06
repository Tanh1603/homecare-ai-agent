"""Fixed customer service-request, quotation, booking, and payment endpoints."""

from typing import Any
from uuid import UUID

from homecare_ai.clients.homecare.client import (
    GatewayResult,
    HomeCareClient,
    parse_list,
    parse_object,
    parse_page,
)
from homecare_ai.clients.homecare.schemas import PageData


class BookingClient:
    def __init__(self, transport: HomeCareClient) -> None:
        self._transport = transport

    async def list_service_requests(
        self, page: int, size: int
    ) -> GatewayResult[PageData]:
        return parse_page(
            await self._transport.get(
                "/api/v1/service-requests", {"page": page, "size": size}
            ),
            page,
            size,
        )

    async def get_service_request(
        self, request_id: UUID
    ) -> GatewayResult[dict[str, Any]]:
        return parse_object(
            await self._transport.get(f"/api/v1/service-requests/{request_id}")
        )

    async def list_quotations(
        self, request_id: UUID
    ) -> GatewayResult[list[dict[str, Any]]]:
        return parse_list(
            await self._transport.get(
                f"/api/v1/service-requests/{request_id}/quotations"
            )
        )

    async def list_revised_quotations(
        self, booking_id: UUID
    ) -> GatewayResult[list[dict[str, Any]]]:
        return parse_list(
            await self._transport.get(
                f"/api/v1/bookings/{booking_id}/revised-quotations"
            )
        )

    async def list_bookings(
        self, page: int, size: int, status: str | None
    ) -> GatewayResult[PageData]:
        params: dict[str, str | int] = {"page": page, "size": size}
        if status and status.strip():
            params["status"] = status.strip()
        return parse_page(
            await self._transport.get("/api/v1/bookings", params), page, size
        )

    async def get_booking(self, booking_id: UUID) -> GatewayResult[dict[str, Any]]:
        return parse_object(await self._transport.get(f"/api/v1/bookings/{booking_id}"))

    async def get_payment_summary(
        self, booking_id: UUID
    ) -> GatewayResult[dict[str, Any]]:
        return parse_object(
            await self._transport.get(f"/api/v1/bookings/{booking_id}/payments")
        )
