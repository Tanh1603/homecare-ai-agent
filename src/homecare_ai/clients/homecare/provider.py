"""Fixed service-catalog and eligible-provider endpoints."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from homecare_ai.clients.homecare.client import (
    GatewayResult,
    HomeCareClient,
    parse_list,
    parse_page,
)
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.clients.homecare.schemas import PageData, ServiceAvailabilityResponse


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

    async def get_service_availability(
        self,
        service_id: UUID,
        *,
        date: str | None = None,
        starts_at: str | None = None,
        ends_at: str | None = None,
        province_code: str | None = None,
        ward_code: str | None = None,
        timeout_seconds: float = 2.5,
    ) -> GatewayResult[ServiceAvailabilityResponse]:
        params: dict[str, str | int] = {}
        if date:
            params["date"] = date
        if starts_at:
            params["startsAt"] = starts_at
        if ends_at:
            params["endsAt"] = ends_at
        if province_code:
            params["provinceCode"] = province_code
        if ward_code:
            params["wardCode"] = ward_code
        raw = await self._transport.get(
            f"/api/v1/services/{service_id}/availability",
            params or None,
            allow_missing=True,
            timeout_seconds=timeout_seconds,
            max_retries=0,
        )
        if raw.status is not ReadStatus.OK:
            return GatewayResult(
                raw.status,
                trace_id=raw.trace_id,
                retries=raw.retries,
                latency_ms=raw.latency_ms,
                upstream=raw.upstream,
            )
        try:
            parsed = ServiceAvailabilityResponse.model_validate(raw.data)
            return GatewayResult(
                ReadStatus.OK,
                parsed,
                raw.trace_id,
                retries=raw.retries,
                latency_ms=raw.latency_ms,
                upstream=raw.upstream,
            )
        except ValidationError:
            return GatewayResult(
                ReadStatus.UNAVAILABLE,
                trace_id=raw.trace_id,
                retries=raw.retries,
                latency_ms=raw.latency_ms,
                upstream=raw.upstream,
            )
