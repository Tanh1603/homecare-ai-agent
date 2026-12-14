"""Live E2E Gateway integration test for HomeCare AI Agent read-only tools.

Runs only when AI_TEST_E2E_GATEWAY_URL, AI_TEST_E2E_JWKS_URL, and
AI_TEST_E2E_SEED_MANIFEST are provided (targeting the isolated homecare-e2e stack).
"""

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import httpx
import pytest
from pydantic_ai import RunContext

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.outputs import ReplyPlan, render_reply
from homecare_ai.clients.homecare import ConfirmedArea, HomeCareClient, HomeCareClients
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.tools.commerce import (
    check_part_compatibility,
    get_order_details,
    list_my_orders,
    list_order_returns,
    search_products,
)
from homecare_ai.tools.household import (
    check_warranty,
    get_care_history,
    get_device_details,
    get_maintenance_schedules,
    get_my_devices,
)
from homecare_ai.tools.provider import find_eligible_providers
from homecare_ai.tools.references import ReferenceRegistry


async def _mint_e2e_token(jwks_url: str, ident: dict[str, str]) -> str:
    async with httpx.AsyncClient(base_url=jwks_url, timeout=10.0) as client:
        resp = await client.post(
            "/e2e/token",
            json={
                "sub": ident["sub"],
                "email": ident["email"],
                "roles": [ident["role"]],
                "user_status": ident.get("status", "ACTIVE"),
                "full_name": f"E2E {ident['key']}",
            },
        )
        resp.raise_for_status()
        return str(resp.json()["access_token"])


@pytest.mark.asyncio
async def test_live_e2e_gateway_authoritative_reads_and_pii_isolation() -> None:
    gw_url = os.getenv("AI_TEST_E2E_GATEWAY_URL")
    jwks_url = os.getenv("AI_TEST_E2E_JWKS_URL")
    manifest_raw = os.getenv("AI_TEST_E2E_SEED_MANIFEST")
    if not gw_url or not jwks_url or not manifest_raw:
        pytest.skip(
            "Set AI_TEST_E2E_GATEWAY_URL, AI_TEST_E2E_JWKS_URL, and AI_TEST_E2E_SEED_MANIFEST"
        )

    seed = json.loads(Path(manifest_raw).read_text(encoding="utf-8"))
    cust_a = seed["identities"]["customerA"]
    token_a = await _mint_e2e_token(jwks_url, cust_a)
    raw_device_id = seed["devices"]["deviceAcA1"]["id"]

    async with httpx.AsyncClient(
        base_url=gw_url,
        headers={"Authorization": f"Bearer {token_a}", "Accept": "application/json"},
        timeout=15.0,
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)),
            ReferenceRegistry(cust_a["sub"]),
            confirmed_area=ConfirmedArea(province_code="79", ward_code="26734"),
        )
        ctx = cast(RunContext[HomeCareContext], SimpleNamespace(deps=deps))

        # 1. Household: devices, details, warranty, care history, maintenance schedule
        devs = json.loads(await get_my_devices(ctx))
        assert devs["status"] == ReadStatus.OK.value
        assert raw_device_id not in json.dumps(devs)
        target_dev = next(
            d for d in devs["items"] if d["name"] == "May lanh phong khach"
        )
        dev_ref = target_dev["ref"]

        det = json.loads(await get_device_details(ctx, dev_ref))
        assert det["status"] == ReadStatus.OK.value
        assert det["items"][0]["brand"] == "Daikin"

        warr = json.loads(await check_warranty(ctx, dev_ref))
        assert warr["status"] == ReadStatus.OK.value

        care = json.loads(await get_care_history(ctx, dev_ref))
        assert care["status"] == ReadStatus.OK.value

        sched = json.loads(await get_maintenance_schedules(ctx, dev_ref))
        assert sched["status"] == ReadStatus.OK.value

        # 2. Provider: eligible services in confirmed area
        elig = json.loads(await find_eligible_providers(ctx, "AC_CLEANING_MAINTENANCE"))
        assert elig["status"] == ReadStatus.OK.value

        # 3. Commerce: product search, compatibility, COD orders, order details, returns
        prods = json.loads(await search_products(ctx, q="acFilterWarranty"))
        assert prods["status"] == ReadStatus.OK.value
        prod_ref = prods["items"][0]["ref"]

        compat = json.loads(
            await check_part_compatibility(ctx, prod_ref, "AC", "Daikin", "FTKF25")
        )
        assert compat["status"] == ReadStatus.OK.value

        orders = json.loads(await list_my_orders(ctx))
        assert orders["status"] == ReadStatus.OK.value
        cod_order = next(
            o for o in orders["items"] if o.get("paymentMethod") == "COD"
        )
        order_ref = cod_order["ref"]

        order_det = json.loads(await get_order_details(ctx, order_ref))
        assert order_det["status"] == ReadStatus.OK.value
        assert cust_a["sub"] not in json.dumps(order_det)
        assert "123 Le Loi" not in json.dumps(order_det)

        rets = json.loads(await list_order_returns(ctx, order_ref))
        assert rets["status"] in (ReadStatus.OK.value, ReadStatus.EMPTY.value)

        # Render grounded Vietnamese reply and ensure zero raw UUIDs leak
        reply = render_reply(
            ReplyPlan(
                kind="answer",
                evidence_refs=[
                    warr["evidence_ref"],
                    sched["evidence_ref"],
                    order_det["evidence_ref"],
                ],
            ),
            deps.evidence,
        )
        assert raw_device_id not in reply.text
        assert "Hồ sơ bảo hành" in reply.text
        assert "Lịch bảo dưỡng định kỳ" in reply.text
        assert "Chi tiết đơn hàng" in reply.text
