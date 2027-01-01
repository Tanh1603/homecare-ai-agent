"""Server-owned UI block enrichment: localized labels, coverage/bookable flags, and badge semantics."""

from __future__ import annotations

from typing import Any

from homecare_ai.presentation.formatter import (
    badge_variant_for_status,
    format_vn_datetime,
    safe_enum_label,
)


def _localize_compound_subtitle(raw: str | None) -> str | None:
    if not raw:
        return None
    parts = [p.strip() for p in raw.split("·") if p.strip()]
    if not parts:
        return None
    localized: list[str] = []
    for part in parts:
        formatted_dt = format_vn_datetime(part)
        if formatted_dt and formatted_dt != part:
            localized.append(formatted_dt)
        else:
            localized.append(safe_enum_label(part) or part)
    return " · ".join(localized)


def enrich_ui_block(block: dict[str, Any]) -> dict[str, Any]:
    """Attach normalized Vietnamese labels and deterministic UI action flags to a single UiBlock."""
    out = dict(block)
    btype = str(out.get("type") or "")

    if btype == "service_card":
        coverage = out.get("coverage_matched")
        bookable = out.get("bookable")
        if not isinstance(bookable, bool):
            bookable = coverage is not False
        out["bookable"] = bookable
        if coverage is True:
            out["badge_variant"] = "success"
        elif coverage is False:
            out["badge_variant"] = "warning"
            out["bookable"] = False
        else:
            out.setdefault("badge_variant", "outline")
        return out

    if btype in {
        "order_card",
        "booking_card",
        "quotation_card",
        "warranty_card",
        "maintenance_card",
    }:
        raw_status = out.get("status")
        if isinstance(raw_status, str) and raw_status.strip():
            out["badge_variant"] = badge_variant_for_status(raw_status)
            out["status"] = safe_enum_label(raw_status)
        raw_sub = out.get("subtitle")
        if isinstance(raw_sub, str) and raw_sub.strip():
            out["subtitle"] = _localize_compound_subtitle(raw_sub)
        raw_start = out.get("scheduled_start")
        if isinstance(raw_start, str) and raw_start.strip():
            out["scheduled_start"] = format_vn_datetime(raw_start)
        return out

    if btype == "diagnostic_card":
        safety = str(out.get("safety_status") or "").lower()
        if safety == "hazard":
            out["badge_variant"] = "destructive"
        elif safety == "caution":
            out["badge_variant"] = "warning"
        else:
            out["badge_variant"] = "secondary"
        return out

    return out


def enrich_ui_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Apply server-owned enrichment uniformly to every UiBlock before persistence or rendering."""
    return [enrich_ui_block(b) for b in blocks]
