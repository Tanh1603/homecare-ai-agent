"""Fixed customer commerce, compatibility, COD order, and return endpoints."""

from uuid import UUID

from homecare_ai.clients.homecare.client import (
    GatewayResult,
    HomeCareClient,
    parse_object,
    parse_page,
)
from homecare_ai.clients.homecare.schemas import PageData


class CommerceClient:
    def __init__(self, transport: HomeCareClient) -> None:
        self._transport = transport

    async def list_products(
        self,
        page: int,
        size: int,
        category: str | None = None,
        query: str | None = None,
        in_stock: bool | None = None,
    ) -> GatewayResult[PageData]:
        params: dict[str, str | int] = {"page": page, "size": size}
        if category is not None:
            params["category"] = category
        if query is not None:
            params["q"] = query
        if in_stock is not None:
            params["inStock"] = "true" if in_stock else "false"
        return parse_page(
            await self._transport.get("/api/v1/products", params), page, size
        )

    async def check_compatibility(
        self,
        part_product_id: UUID,
        device_type: str,
        device_brand: str,
        device_model: str,
    ) -> GatewayResult[dict[str, object]]:
        return parse_object(
            await self._transport.get(
                "/api/v1/products/compatible",
                {
                    "partProductId": str(part_product_id),
                    "deviceType": device_type,
                    "deviceBrand": device_brand,
                    "deviceModel": device_model,
                },
            )
        )

    async def list_orders(
        self,
        page: int,
        size: int,
        status: str | None = None,
    ) -> GatewayResult[PageData]:
        params: dict[str, str | int] = {"page": page, "size": size}
        if status is not None:
            params["status"] = status
        return parse_page(
            await self._transport.get("/api/v1/orders", params), page, size
        )

    async def get_order(self, order_id: UUID) -> GatewayResult[dict[str, object]]:
        return parse_object(await self._transport.get(f"/api/v1/orders/{order_id}"))

    async def list_order_returns(
        self, order_id: UUID, page: int, size: int
    ) -> GatewayResult[PageData]:
        return parse_page(
            await self._transport.get(
                f"/api/v1/orders/{order_id}/returns",
                {"page": page, "size": size},
            ),
            page,
            size,
        )
