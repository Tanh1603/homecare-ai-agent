"""Immutable session snapshot and ConfirmedArea hydration from verified JWT/address data.

Shared by both synchronous API turns and asynchronous worker execution so province-only
and ward-level ConfirmedArea records stay consistent across the entire pipeline.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from homecare_ai.clients.homecare import ConfirmedArea, HomeCareClients
from homecare_ai.tools.evidence import ReadStatus


@dataclass(frozen=True)
class SessionSnapshot:
    """Immutable authenticated customer snapshot hydrated once per turn."""

    owner_id: str
    confirmed_area: ConfirmedArea | None = None
    actor_email: str | None = None
    actor_phone: str | None = None


def area_from_address_row(row: Mapping[str, Any]) -> ConfirmedArea | None:
    """Extract a valid ConfirmedArea from a household address DTO (province-only or ward-level)."""
    province = row.get("provinceCode")
    ward = row.get("wardCode")
    p_code = (
        province.strip() if isinstance(province, str) and province.strip() else None
    )
    w_code = ward.strip() if isinstance(ward, str) and ward.strip() else None
    if p_code is None and w_code is None:
        return None
    return ConfirmedArea(province_code=p_code, ward_code=w_code)


def serialize_confirmed_area(
    area: ConfirmedArea | None,
) -> dict[str, str | None] | None:
    if area is None:
        return None
    p_code = (area.province_code or "").strip() or None
    w_code = (area.ward_code or "").strip() or None
    if p_code is None and w_code is None:
        return None
    return {"province_code": p_code, "ward_code": w_code}


def deserialize_confirmed_area(raw_area: Any) -> ConfirmedArea | None:
    """Restore ConfirmedArea safely for both province-only and province+ward payloads."""
    if not isinstance(raw_area, Mapping):
        return None
    raw_p = raw_area.get("province_code")
    raw_w = raw_area.get("ward_code")
    p_code = str(raw_p).strip() if isinstance(raw_p, str) and raw_p.strip() else None
    w_code = str(raw_w).strip() if isinstance(raw_w, str) and raw_w.strip() else None
    if p_code is None and w_code is None:
        return None
    return ConfirmedArea(province_code=p_code, ward_code=w_code)


async def hydrate_confirmed_area(
    clients: HomeCareClients,
    address_id: UUID | None,
) -> tuple[ConfirmedArea | None, ReadStatus]:
    """Hydrate ConfirmedArea from explicit address_id or customer default/sole saved address.

    Returns ``(area, ReadStatus)`` so HTTP boundaries can translate REAUTH_REQUIRED,
    INACCESSIBLE, INVALID, and UNAVAILABLE into exact API status codes without leaking
    FastAPI dependencies into the domain layer.
    """
    if address_id is not None:
        res = await clients.household.get_address(address_id)
        if res.status is not ReadStatus.OK:
            return None, res.status
        if not res.data:
            return None, ReadStatus.OK
        return area_from_address_row(res.data), ReadStatus.OK

    listed = await clients.household.list_addresses()
    if listed.status is ReadStatus.REAUTH_REQUIRED:
        return None, ReadStatus.REAUTH_REQUIRED
    if listed.status is not ReadStatus.OK or not listed.data:
        return None, ReadStatus.OK
    default = next(
        (row for row in listed.data if row.get("defaultShipping") is True), None
    )
    if default is not None:
        return area_from_address_row(default), ReadStatus.OK
    if len(listed.data) == 1:
        return area_from_address_row(listed.data[0]), ReadStatus.OK
    return None, ReadStatus.OK
