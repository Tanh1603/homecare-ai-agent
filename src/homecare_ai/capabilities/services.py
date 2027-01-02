"""Intent-oriented service discovery capability with code-enforced ConfirmedArea coverage
and live backend availability verification.

Locks both regional coverage and live schedule availability in Python:
- When ``ctx.deps.confirmed_area`` is known and a category is provided, queries
  ``/api/v1/services/eligible`` FIRST and marks returned offerings ``coverageMatched=True,
  bookable=True``.
- When ``TimeRequest`` carries a concrete hour/window (or ``requested_time`` is passed),
  verifies up to top 3 ``coverageMatched=True`` offerings in parallel against
  ``GET /api/v1/services/{serviceId}/availability`` (timeout 2.5s) using internal UUIDs
  resolved from opaque ``ReferenceRegistry`` refs (never exposing raw ``serviceId`` to LLM):
  - ``available=True`` -> ``slotVerified=True, bookable=True``
  - ``available=False`` -> ``slotVerified=False, bookable=True`` + real ``operatingBounds`` & ``suggestedWindows``
  - timeout / 5xx -> safe fallback ``slotVerified=False`` (never crashes, never fakes True)
"""

from __future__ import annotations

import asyncio
import dataclasses
import re
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic_ai import RunContext

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.cancellation import RunCancelledError
from homecare_ai.clients.homecare.provider import ConfirmedArea
from homecare_ai.clients.homecare.schemas import ServiceAvailabilityResponse
from homecare_ai.metrics import METRICS
from homecare_ai.tools.evidence import (
    ReadResult,
    ReadStatus,
    project_list,
    project_page,
    valid_page,
)
from homecare_ai.tools.provider import (
    MAX_CATALOG_PAGE_SIZE,
    _is_valid_category,
    _offering,
    filter_catalog_read_result,
)
from homecare_ai.tools.references import ResourceType
from homecare_ai.workflows.intent_schema import TimePeriod, TimeRequest

VN_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")
AVAILABILITY_TOP_K = 3
AVAILABILITY_TIMEOUT_S = 2.5
AVAILABILITY_MAX_HORIZON_DAYS = 30

# Fallback bounds used ONLY when no live /services/{id}/availability response is available.
DEFAULT_OPEN_HOUR = 7
DEFAULT_CLOSE_HOUR = 21

_ISO_DATE_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
_DM_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?\b")
_HOUR_MIN_RE = re.compile(r"(?i)(?<!\d)(\d{1,2})\s*(?:h|:|gi[oờ]\s*)(\d{2})?(?!\d)")
_NEXT_2_DAYS_RE = re.compile(
    r"(?i)(?<!\w)(?:ngày\s+kia|ngay\s+kia|ngày\s+mốt|ngay\s+mot|mốt)(?!\w)"
)
_TOMORROW_RE = re.compile(
    r"(?i)(?<!\w)(?:ngày\s+mai|ngay\s+mai|sáng\s+mai|sang\s+mai|chiều\s+mai|chieu\s+mai|tối\s+mai|toi\s+mai|mai)(?!\w)"
)
_TODAY_RE = re.compile(
    r"(?i)(?<!\w)(?:hôm\s+nay|hom\s+nay|sáng\s+nay|sang\s+nay|chiều\s+nay|chieu\s+nay|tối\s+nay|toi\s+nay)(?!\w)"
)
_AM_HINT_RE = re.compile(r"(?i)(?<!\w)(?:sáng|sang|am)(?!\w)")
_PM_HINT_RE = re.compile(r"(?i)(?<!\w)(?:chiều|chieu|tối|toi|đêm|dem|pm)(?!\w)")


@dataclasses.dataclass(frozen=True)
class AvailabilityQueryWindow:
    """Resolved Asia/Ho_Chi_Minh query parameters for GET /services/{id}/availability."""

    date_iso: str
    starts_at: str | None = None
    ends_at: str | None = None
    label: str | None = None


def resolve_availability_query(
    time_request: TimeRequest | None,
    requested_time_text: str | None = None,
    *,
    now: datetime | None = None,
) -> AvailabilityQueryWindow | None:
    """Translate structured TimeRequest (or raw time phrase) into valid VN-timezone query params."""
    if time_request is None and not (
        requested_time_text and requested_time_text.strip()
    ):
        return None

    ref_now = (now or datetime.now(VN_ZONE)).astimezone(VN_ZONE)
    today = ref_now.date()
    raw = (
        (time_request.raw_text if time_request and time_request.raw_text else None)
        or (requested_time_text.strip() if requested_time_text else None)
        or ""
    ).strip()

    start_h = time_request.start_hour_24h if time_request else None
    end_h = time_request.end_hour_24h if time_request else None
    start_m = 0
    end_m = 0

    raw_hour_matches: list[tuple[int, int, int, int]] = []
    if raw:
        for m_hr in _HOUR_MIN_RE.finditer(raw):
            ph = int(m_hr.group(1))
            pm = int(m_hr.group(2)) if m_hr.group(2) else 0
            if 0 <= ph <= 23 and 0 <= pm <= 59:
                raw_hour_matches.append((ph, pm, m_hr.start(), m_hr.end()))

    def _apply_local_meridiem(
        hour: int, match_idx: int, matches: list[tuple[int, int, int, int]]
    ) -> int:
        if not (1 <= hour <= 11):
            return hour
        _, _, m_start, m_end = matches[match_idx]
        prev_end = matches[match_idx - 1][3] if match_idx > 0 else 0
        next_start = (
            matches[match_idx + 1][2] if match_idx + 1 < len(matches) else len(raw)
        )
        # Prefer hints immediately after this hour (e.g. "10h sáng", "2h chiều"), then before it.
        after_slice = raw[m_end:next_start]
        before_slice = raw[prev_end:m_start]
        if _AM_HINT_RE.search(after_slice):
            return hour
        if _PM_HINT_RE.search(after_slice):
            return hour + 12
        if _AM_HINT_RE.search(before_slice):
            return hour
        if _PM_HINT_RE.search(before_slice):
            return hour + 12
        return hour

    if start_h is None and raw_hour_matches:
        parsed_h, parsed_m, _, _ = raw_hour_matches[0]
        parsed_h = _apply_local_meridiem(parsed_h, 0, raw_hour_matches)
        start_h = parsed_h
        start_m = parsed_m
        if end_h is None and len(raw_hour_matches) >= 2:
            eh, em, _, _ = raw_hour_matches[1]
            eh = _apply_local_meridiem(eh, 1, raw_hour_matches)
            if (eh, em) > (start_h, start_m):
                end_h = eh
                end_m = em
    elif start_h is not None and raw_hour_matches:
        matched_start_idx: int | None = None
        for idx_m, (ph, pm, _, _) in enumerate(raw_hour_matches):
            if ph == start_h or (1 <= ph <= 11 and ph + 12 == start_h):
                start_m = pm
                matched_start_idx = idx_m
                break
        if end_h is not None:
            for idx_m, (ph, pm, _, _) in enumerate(raw_hour_matches):
                if matched_start_idx is not None and idx_m <= matched_start_idx:
                    continue
                if ph == end_h or (1 <= ph <= 11 and ph + 12 == end_h):
                    end_m = pm
                    break

    if start_h is None and time_request is not None and time_request.period is not None:
        if time_request.period == TimePeriod.EARLY_MORNING:
            start_h = 5
        elif time_request.period == TimePeriod.LATE_NIGHT:
            start_h = 22

    # Parse target local date
    target_date: date | None = None
    m_iso = _ISO_DATE_RE.search(raw)
    if m_iso:
        try:
            target_date = date(
                int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
            )
        except ValueError:
            target_date = None
    if target_date is None:
        m_dm = _DM_DATE_RE.search(raw)
        if m_dm:
            day_i, mon_i = int(m_dm.group(1)), int(m_dm.group(2))
            yr_i = int(m_dm.group(3)) if m_dm.group(3) else today.year
            try:
                cand = date(yr_i, mon_i, day_i)
                if not m_dm.group(3) and cand < today:
                    cand = date(yr_i + 1, mon_i, day_i)
                target_date = cand
            except ValueError:
                target_date = None
    if target_date is None:
        if _NEXT_2_DAYS_RE.search(raw):
            target_date = today + timedelta(days=2)
        elif _TOMORROW_RE.search(raw):
            target_date = today + timedelta(days=1)
        elif _TODAY_RE.search(raw):
            target_date = today

    if target_date is None and start_h is not None:
        target_date = (
            today
            if (start_h, start_m) > (ref_now.hour, ref_now.minute)
            else today + timedelta(days=1)
        )

    if target_date is None:
        return None
    if target_date < today or target_date > today + timedelta(
        days=AVAILABILITY_MAX_HORIZON_DAYS
    ):
        return None

    starts_at_iso: str | None = None
    ends_at_iso: str | None = None
    if start_h is not None:
        start_dt = datetime(
            target_date.year,
            target_date.month,
            target_date.day,
            start_h,
            start_m,
            tzinfo=VN_ZONE,
        )
        if start_dt < ref_now - timedelta(seconds=60):
            return None
        starts_at_iso = start_dt.isoformat()
        if end_h is not None and (end_h, end_m) > (start_h, start_m):
            end_dt = datetime(
                target_date.year,
                target_date.month,
                target_date.day,
                end_h,
                end_m,
                tzinfo=VN_ZONE,
            )
            ends_at_iso = end_dt.isoformat()

    label = raw or (
        f"{start_h:02d}:{start_m:02d}"
        if start_h is not None
        else target_date.isoformat()
    )
    return AvailabilityQueryWindow(
        date_iso=target_date.isoformat(),
        starts_at=starts_at_iso,
        ends_at=ends_at_iso,
        label=label,
    )


async def enrich_services_with_live_availability(
    ctx: RunContext[HomeCareContext],
    result: ReadResult,
    *,
    requested_time: str | None = None,
) -> ReadResult:
    """Verify up to top-3 coverageMatched offerings against GET /services/{id}/availability in parallel."""
    if result.status != ReadStatus.OK or not result.items:
        return result

    time_request = (
        ctx.deps.turn_time_request
        if isinstance(ctx.deps.turn_time_request, TimeRequest)
        else None
    )
    query_win = resolve_availability_query(time_request, requested_time)
    if query_win is None:
        return result

    # Pick up to top 3 candidate offerings (not already excluded as out-of-coverage).
    targets: list[tuple[int, UUID]] = []
    for idx, item in enumerate(result.items):
        if item.get("coverageMatched") is False:
            continue
        ref = item.get("ref")
        if not isinstance(ref, str) or not ref:
            continue
        service_uuid = ctx.deps.refs.resolve(
            ref, ResourceType.OFFERING, ctx.deps.refs.actor_id
        )
        if service_uuid is None:
            continue
        targets.append((idx, service_uuid))
        if len(targets) >= AVAILABILITY_TOP_K:
            break

    if not targets:
        return result

    area = ctx.deps.confirmed_area
    province_code = area.province_code if area else None
    ward_code = area.ward_code if area else None

    async def _check_one(service_uuid: UUID):
        return await ctx.deps.clients.provider.get_service_availability(
            service_uuid,
            date=query_win.date_iso,
            starts_at=query_win.starts_at,
            ends_at=query_win.ends_at,
            province_code=province_code,
            ward_code=ward_code,
            timeout_seconds=AVAILABILITY_TIMEOUT_S,
        )

    try:
        async with asyncio.timeout(AVAILABILITY_TIMEOUT_S + 0.25):
            raw_results: list[Any] = list(
                await asyncio.gather(
                    *(_check_one(uid) for _, uid in targets),
                    return_exceptions=True,
                )
            )
    except TimeoutError:
        raw_results = [TimeoutError("availability batch timed out")] * len(targets)

    # Never swallow run cancellation or deadline errors as upstream availability fallbacks.
    for res in raw_results:
        if isinstance(res, (asyncio.CancelledError, RunCancelledError)):
            raise res

    items_mut = [dict(item) for item in result.items]
    checked_indices = {idx for idx, _ in targets}
    for idx, entry in enumerate(items_mut):
        if idx not in checked_indices and entry.get("coverageMatched") is not False:
            entry["slotVerified"] = False

    checked_count = len(targets)
    verified_count = 0
    fallback_count = 0
    any_available = False
    verified_outcomes: list[
        tuple[bool, str | None, dict[str, str] | None, list[dict[str, str]]]
    ] = []

    METRICS.inc("availability_checked_count", checked_count)

    for (idx, _uid), res in zip(targets, raw_results, strict=True):
        entry = items_mut[idx]
        if (
            isinstance(res, BaseException)
            or res.status is not ReadStatus.OK
            or res.data is None
        ):
            fallback_count += 1
            entry["slotVerified"] = False
            continue

        avail: ServiceAvailabilityResponse = res.data
        verified_count += 1
        bounds_dict: dict[str, str] | None = (
            {
                "earliestStart": avail.operatingBounds.earliestStart,
                "latestEnd": avail.operatingBounds.latestEnd,
            }
            if avail.operatingBounds is not None
            else None
        )
        suggestions_list: list[dict[str, str]] = [
            {"startsAt": w.startsAt, "endsAt": w.endsAt}
            for w in avail.suggestedWindows[:6]
        ]

        if not avail.coverageMatched:
            entry["coverageMatched"] = False
            entry["bookable"] = False
            entry["slotVerified"] = False
            entry["availabilityReason"] = "OUT_OF_COVERAGE"
            verified_outcomes.append((False, "OUT_OF_COVERAGE", bounds_dict, []))
            continue

        req_status = avail.requestedWindow
        if req_status is not None:
            if req_status.available:
                any_available = True
                entry["slotVerified"] = True
                entry["bookable"] = True
                entry["availabilityReason"] = req_status.reason
                verified_outcomes.append(
                    (True, req_status.reason, bounds_dict, suggestions_list)
                )
            else:
                entry["slotVerified"] = False
                entry["bookable"] = True
                entry["availabilityReason"] = req_status.reason
                verified_outcomes.append(
                    (False, req_status.reason, bounds_dict, suggestions_list)
                )
        else:
            has_slots = any(
                w.startsAt.startswith(avail.date) for w in avail.suggestedWindows
            )
            if has_slots:
                any_available = True
                entry["slotVerified"] = True
                entry["bookable"] = True
                entry["availabilityReason"] = "AVAILABLE"
                verified_outcomes.append(
                    (True, "AVAILABLE", bounds_dict, suggestions_list)
                )
            else:
                date_reason = (
                    "OUTSIDE_OPERATING_HOURS"
                    if avail.operatingBounds is None
                    else "NO_AVAILABLE_TECHNICIAN"
                )
                entry["slotVerified"] = False
                entry["bookable"] = True
                entry["availabilityReason"] = date_reason
                verified_outcomes.append(
                    (False, date_reason, bounds_dict, suggestions_list)
                )

        if bounds_dict is not None:
            entry["operatingBounds"] = bounds_dict
        if suggestions_list:
            entry["suggestedWindows"] = suggestions_list

    chosen = (
        next((o for o in verified_outcomes if o[0]), None)
        or next(
            (o for o in verified_outcomes if o[1] != "OUT_OF_COVERAGE" and o[3]),
            None,
        )
        or next(
            (o for o in verified_outcomes if o[1] != "OUT_OF_COVERAGE"),
            None,
        )
        or (verified_outcomes[0] if verified_outcomes else None)
    )
    rep_reason = chosen[1] if chosen is not None else None
    rep_bounds = chosen[2] if chosen is not None else None
    rep_suggestions = chosen[3] if chosen is not None else []

    if verified_count > 0:
        METRICS.inc("availability_verified_count", verified_count)
    if fallback_count > 0:
        METRICS.inc("availability_fallback_count", fallback_count)

    prev = ctx.deps.availability_summary or {}
    merged_any = bool(prev.get("any_available", False)) or any_available

    def _summary_rank(
        avail_flag: bool,
        reason_val: str | None,
        suggestions_val: list[dict[str, str]],
    ) -> int:
        if avail_flag:
            return 4
        if reason_val and reason_val != "OUT_OF_COVERAGE" and suggestions_val:
            return 3
        if reason_val and reason_val != "OUT_OF_COVERAGE":
            return 2
        if reason_val:
            return 1
        return 0

    prev_reason = prev.get("reason")
    prev_bounds = prev.get("operating_bounds")
    prev_suggestions = prev.get("suggested_windows") or []
    use_new = _summary_rank(
        any_available, rep_reason, rep_suggestions
    ) >= _summary_rank(
        bool(prev.get("any_available", False)), prev_reason, prev_suggestions
    )
    ctx.deps.availability_summary = {
        "checked_count": int(prev.get("checked_count", 0)) + checked_count,
        "verified_count": int(prev.get("verified_count", 0)) + verified_count,
        "fallback_count": int(prev.get("fallback_count", 0)) + fallback_count,
        "any_available": merged_any,
        "reason": rep_reason if use_new else prev_reason,
        "operating_bounds": (rep_bounds or prev_bounds)
        if use_new
        else (prev_bounds or rep_bounds),
        "suggested_windows": (rep_suggestions or prev_suggestions)
        if use_new
        else (prev_suggestions or rep_suggestions),
        "requested_label": query_win.label,
        "date": query_win.date_iso,
    }

    return ReadResult(
        result.status,
        result.operation,
        items=tuple(items_mut),
        page=result.page,
        total_pages=result.total_pages,
        truncated=result.truncated,
    )


@dataclasses.dataclass(frozen=True)
class TimeEvaluation:
    """Structured operating-hours evaluation derived from Layer 2 TimeRequest."""

    is_off_hours: bool
    label: str | None = None
    open_hour: int = DEFAULT_OPEN_HOUR
    close_hour: int = DEFAULT_CLOSE_HOUR


def evaluate_time_request(
    time_request: TimeRequest | None,
    *,
    open_hour: int = DEFAULT_OPEN_HOUR,
    close_hour: int = DEFAULT_CLOSE_HOUR,
) -> TimeEvaluation:
    """Evaluate a structured TimeRequest against provider operating hours (Asia/Ho_Chi_Minh).

    Explicit start/end hours always take precedence over vague period hints (so
    "về khuya nhưng hẹn 9h sáng" with start_hour_24h=9 is NOT flagged off-hours).
    """
    if time_request is None:
        return TimeEvaluation(
            is_off_hours=False, open_hour=open_hour, close_hour=close_hour
        )

    start_h = time_request.start_hour_24h
    end_h = time_request.end_hour_24h
    raw_label = (time_request.raw_text or "").strip() or None

    if start_h is not None:
        start_outside = start_h < open_hour or start_h >= close_hour
        end_outside = end_h is not None and (end_h < open_hour or end_h > close_hour)
        if start_outside or end_outside:
            fallback_label = (
                f"{start_h:02d}:00–{end_h:02d}:00"
                if end_h is not None
                else f"{start_h:02d}:00"
            )
            return TimeEvaluation(
                is_off_hours=True,
                label=raw_label or fallback_label,
                open_hour=open_hour,
                close_hour=close_hour,
            )
        return TimeEvaluation(
            is_off_hours=False,
            label=raw_label,
            open_hour=open_hour,
            close_hour=close_hour,
        )

    if end_h is not None:
        if end_h < open_hour or end_h > close_hour:
            return TimeEvaluation(
                is_off_hours=True,
                label=raw_label or f"{end_h:02d}:00",
                open_hour=open_hour,
                close_hour=close_hour,
            )
        return TimeEvaluation(
            is_off_hours=False,
            label=raw_label,
            open_hour=open_hour,
            close_hour=close_hour,
        )

    if time_request.period in {TimePeriod.EARLY_MORNING, TimePeriod.LATE_NIGHT}:
        default_period_label = (
            "sáng sớm (trước 07:00)"
            if time_request.period == TimePeriod.EARLY_MORNING
            else "đêm muộn (sau 21:00)"
        )
        return TimeEvaluation(
            is_off_hours=True,
            label=raw_label or default_period_label,
            open_hour=open_hour,
            close_hour=close_hour,
        )

    return TimeEvaluation(
        is_off_hours=False,
        label=raw_label,
        open_hour=open_hour,
        close_hour=close_hour,
    )


def _has_area(area: ConfirmedArea | None) -> bool:
    return area is not None and bool(
        (area.province_code or "").strip() or (area.ward_code or "").strip()
    )


def _tag_items(
    result: ReadResult,
    *,
    operation: str | None = None,
    coverage_matched: bool | None,
    bookable: bool,
    slot_verified: bool | None = None,
    requested_time: str | None = None,
) -> ReadResult:
    op = operation or result.operation
    if result.status != ReadStatus.OK:
        return ReadResult(
            result.status,
            op,
            items=result.items,
            page=result.page,
            total_pages=result.total_pages,
            truncated=result.truncated,
        )
    tagged: list[dict[str, Any]] = []
    for item in result.items:
        enriched = dict(item)
        enriched["coverageMatched"] = coverage_matched
        enriched["bookable"] = bookable
        if slot_verified is not None:
            enriched["slotVerified"] = slot_verified
        if requested_time:
            enriched["requestedTime"] = requested_time
        tagged.append(enriched)
    return ReadResult(
        result.status,
        op,
        items=tuple(tagged),
        page=result.page,
        total_pages=result.total_pages,
        truncated=result.truncated,
    )


async def find_services_for_customer(
    ctx: RunContext[HomeCareContext],
    query: str | None = None,
    category: str | None = None,
    provider_ref: str | None = None,
    max_price_vnd: int | None = None,
    min_rating: float | None = None,
    requested_time: str | None = None,
    page: int = 1,
    size: int = 20,
) -> str:
    """Discover service offerings while deterministically enforcing ConfirmedArea coverage."""
    if not valid_page(page, size) or size > MAX_CATALOG_PAGE_SIZE:
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "services"))
    if max_price_vnd is not None and max_price_vnd <= 0:
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "services"))
    if min_rating is not None and not (0.0 <= min_rating <= 5.0):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "services"))
    if category is not None and not category.strip():
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "services"))
    if query is not None and not query.strip():
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "services"))

    clean_category = category.strip() if category else None
    if clean_category is not None and not _is_valid_category(
        clean_category, ctx.deps.active_category_codes
    ):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "services"))
    clean_query = query.strip() if query else None
    clean_req_time = (
        requested_time.strip()
        if isinstance(requested_time, str) and requested_time.strip()
        else None
    )
    slot_verified: bool | None = False if clean_req_time else None

    provider_id: UUID | None = None
    if provider_ref is not None:
        provider_id = ctx.deps.refs.resolve(
            provider_ref, ResourceType.PROVIDER, ctx.deps.refs.actor_id
        )
        if provider_id is None:
            return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "services"))

    area = ctx.deps.confirmed_area
    eff_max_price, eff_min_rating = ctx.deps.resolve_turn_catalog_filters(
        max_price_vnd, min_rating
    )

    # Path 1: ConfirmedArea + explicit category (+ no specific provider filter) ->
    # deterministically query /services/eligible FIRST so out-of-city providers never leak.
    if _has_area(area) and clean_category is not None and provider_id is None:
        assert area is not None
        elig_raw = await ctx.deps.clients.provider.find_eligible_services(
            clean_category, area
        )
        elig_proj = project_list(
            elig_raw,
            "eligible_services",
            lambda item: _offering(item, ctx, clean_category),
            maximum=100,
        )
        elig_proj = filter_catalog_read_result(
            elig_proj,
            max_price_vnd=eff_max_price,
            min_rating=eff_min_rating,
            price_keys=("fixedPriceVnd", "basePrice"),
        )
        tagged = _tag_items(
            elig_proj,
            operation="eligible_services",
            coverage_matched=True,
            bookable=True,
            slot_verified=slot_verified,
            requested_time=clean_req_time,
        )
        tagged = await enrich_services_with_live_availability(
            ctx, tagged, requested_time=clean_req_time
        )
        return ctx.deps.record(tagged)

    # Path 2: General search (/services) — e.g. free-text query, specific provider, or no area yet.
    raw_page = await ctx.deps.clients.provider.search_services(
        clean_category,
        clean_query,
        provider_id,
        page,
        size,
    )
    projected = project_page(
        raw_page,
        "services",
        lambda item: _offering(item, ctx, clean_category),
    )
    if (
        projected.status == ReadStatus.EMPTY
        and clean_category is not None
        and clean_query is not None
    ):
        retry_raw = await ctx.deps.clients.provider.search_services(
            clean_category,
            None,
            provider_id,
            page,
            size,
        )
        projected = project_page(
            retry_raw,
            "services",
            lambda item: _offering(item, ctx, clean_category),
        )

    projected = filter_catalog_read_result(
        projected,
        max_price_vnd=eff_max_price,
        min_rating=eff_min_rating,
        price_keys=("fixedPriceVnd", "basePrice"),
    )

    if projected.status != ReadStatus.OK:
        return ctx.deps.record(projected)

    # When ConfirmedArea is known, cross-check discovered categories against /services/eligible
    # to prevent showing out-of-coverage providers as bookable.
    if _has_area(area) and provider_id is None:
        assert area is not None
        categories: list[str] = []
        for item in projected.items:
            cat = str(item.get("category") or "").strip()
            if cat and cat not in categories:
                categories.append(cat)
            if len(categories) >= 2:
                break

        eligible_offering_ids: set[str] = set()
        cross_check_ok = False
        for cat in categories:
            elig_res = await ctx.deps.clients.provider.find_eligible_services(cat, area)
            if elig_res.status in {ReadStatus.OK, ReadStatus.EMPTY}:
                cross_check_ok = True
                for raw_item in elig_res.data or ():
                    if isinstance(raw_item, dict) and raw_item.get("id"):
                        eligible_offering_ids.add(str(raw_item["id"]))

        if cross_check_ok:
            matched_items: list[dict[str, Any]] = []
            for item in projected.items:
                ref = item.get("ref")
                resolved_id = (
                    ctx.deps.refs.resolve(
                        str(ref), ResourceType.OFFERING, ctx.deps.refs.actor_id
                    )
                    if ref
                    else None
                )
                if (
                    resolved_id is not None
                    and str(resolved_id) in eligible_offering_ids
                ):
                    matched_items.append(item)

            if matched_items:
                matched_result = ReadResult(
                    ReadStatus.OK,
                    "eligible_services",
                    items=tuple(matched_items),
                    page=projected.page,
                    total_pages=projected.total_pages,
                    truncated=projected.truncated,
                )
                tagged_matched = _tag_items(
                    matched_result,
                    operation="eligible_services",
                    coverage_matched=True,
                    bookable=True,
                    slot_verified=slot_verified,
                    requested_time=clean_req_time,
                )
                tagged_matched = await enrich_services_with_live_availability(
                    ctx, tagged_matched, requested_time=clean_req_time
                )
                return ctx.deps.record(tagged_matched)

            # None of the searched items cover the customer's ConfirmedArea:
            # return as reference-only (coverageMatched=False, bookable=False) so UI hides CTA.
            return ctx.deps.record(
                _tag_items(
                    projected,
                    operation="services",
                    coverage_matched=False,
                    bookable=False,
                    slot_verified=slot_verified,
                    requested_time=clean_req_time,
                )
            )

        # Cross-check unavailable (e.g. partial upstream or mocked transport):
        # keep items non-bookable rather than risking a false 409 OUTSIDE_COVERAGE.
        return ctx.deps.record(
            _tag_items(
                projected,
                operation="services",
                coverage_matched=False,
                bookable=False,
                slot_verified=slot_verified,
                requested_time=clean_req_time,
            )
        )

    # No ConfirmedArea yet (or explicit provider_ref): mark coverage unknown (None)
    # and still enrich live availability bounds/windows when a time query is present.
    tagged_unknown = _tag_items(
        projected,
        operation="services",
        coverage_matched=None,
        bookable=True,
        slot_verified=slot_verified,
        requested_time=clean_req_time,
    )
    tagged_unknown = await enrich_services_with_live_availability(
        ctx, tagged_unknown, requested_time=clean_req_time
    )
    return ctx.deps.record(tagged_unknown)
