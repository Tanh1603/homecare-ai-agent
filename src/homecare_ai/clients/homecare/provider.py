"""Fixed service-catalog and eligible-provider endpoints."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from homecare_ai.clients.homecare.client import (
    GatewayResult,
    HomeCareClient,
    parse_list,
    parse_page,
)
from homecare_ai.clients.homecare.schemas import PageData


@dataclass(frozen=True)
class ConfirmedArea:
    province_code: str | None = None
    ward_code: str | None = None


class ProviderClient:
    def __init__(self, transport: HomeCareClient) -> None:
        self._transport = transport

    async def search_services(
        self,
        category: str | None,
        query: str | None,
        provider_id: UUID | None,
        page: int,
        size: int,
    ) -> GatewayResult[PageData]:
        params: dict[str, str | int] = {
            "page": page,
            "size": size,
            "includeInactive": "false",
        }
        if category:
            params["category"] = category
        if query:
            params["q"] = query
        if provider_id is not None:
            params["providerId"] = str(provider_id)
        return parse_page(
            await self._transport.get("/api/v1/services", params), page, size
        )

    async def find_eligible_services(
        self, category: str, area: ConfirmedArea
    ) -> GatewayResult[list[dict[str, Any]]]:
        params: dict[str, str | int] = {"category": category}
        if area.province_code:
            params["provinceCode"] = area.province_code
        if area.ward_code:
            params["wardCode"] = area.ward_code
        return parse_list(
            await self._transport.get("/api/v1/services/eligible", params), maximum=100
        )

    async def list_service_categories(self) -> GatewayResult[list[dict[str, Any]]]:
        return parse_list(
            await self._transport.get("/api/v1/service-categories", count_call=False),
            maximum=200,
        )
