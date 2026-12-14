"""Fixed customer-device endpoints."""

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


class HouseholdClient:
    def __init__(self, transport: HomeCareClient) -> None:
        self._transport = transport

    async def list_devices(
        self, page: int, size: int, status: str | None
    ) -> GatewayResult[PageData]:
        params: dict[str, str | int] = {"page": page, "size": size}
        if status is not None:
            params["status"] = status
        return parse_page(
            await self._transport.get("/api/v1/devices", params), page, size
        )

    async def get_device(self, device_id: UUID) -> GatewayResult[dict[str, object]]:
        return parse_object(await self._transport.get(f"/api/v1/devices/{device_id}"))

    async def list_care_history(
        self, device_id: UUID, page: int, size: int
    ) -> GatewayResult[PageData]:
        return parse_page(
            await self._transport.get(
                f"/api/v1/devices/{device_id}/care-history",
                {"page": page, "size": size},
            ),
            page,
            size,
        )

    async def list_warranties(
        self, device_id: UUID, page: int, size: int
    ) -> GatewayResult[PageData]:
        return parse_page(
            await self._transport.get(
                f"/api/v1/devices/{device_id}/warranties",
                {"page": page, "size": size},
            ),
            page,
            size,
        )

    async def list_maintenance_schedules(
        self, device_id: UUID, page: int, size: int
    ) -> GatewayResult[PageData]:
        return parse_page(
            await self._transport.get(
                f"/api/v1/devices/{device_id}/maintenance-schedules",
                {"page": page, "size": size},
            ),
            page,
            size,
        )

    async def list_addresses(self) -> GatewayResult[list[dict[str, Any]]]:
        return parse_list(await self._transport.get("/api/v1/addresses"), maximum=100)

    async def get_address(self, address_id: UUID) -> GatewayResult[dict[str, Any]]:
        return parse_object(
            await self._transport.get(f"/api/v1/addresses/{address_id}")
        )
