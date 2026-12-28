"""Model-facing catalog discovery and confirmed-area provider reads."""

import asyncio
import re
from collections.abc import Callable
from time import monotonic
from typing import Any
from uuid import UUID

from pydantic_ai import RunContext

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.clients.homecare.provider import ProviderClient
from homecare_ai.tools.evidence import (
    ReadResult,
    nonnegative_int,
    optional_float,
    optional_int,
    optional_text,
    project_list,
    project_page,
    text,
    valid_page,
)
from homecare_ai.tools.references import ResourceType

MAX_CATALOG_PAGE_SIZE = 50
# Must match ServiceCategoryService.CODE_PATTERN in homecare-api provider-service.
_CATEGORY_CODE_RE = re.compile(r"^[A-Z0-9_]{2,50}$")
_DEFAULT_CATEGORY_TTL_SECONDS = 300.0
_DEFAULT_CATEGORY_FAILURE_TTL_SECONDS = 30.0
_DEFAULT_CATEGORY_TIMEOUT_SECONDS = 3.0


class ServiceCategoryCache:
    """In-memory TTL cache for active service categories with single-flight refresh."""

    def __init__(
        self,
        ttl_seconds: float = _DEFAULT_CATEGORY_TTL_SECONDS,
        timeout_seconds: float = _DEFAULT_CATEGORY_TIMEOUT_SECONDS,
        failure_ttl_seconds: float = _DEFAULT_CATEGORY_FAILURE_TTL_SECONDS,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._timeout_seconds = timeout_seconds
        self._failure_ttl_seconds = failure_ttl_seconds
        self._clock = clock
        self._lock = asyncio.Lock()
        self._entries: tuple[tuple[str, str], ...] = ()
        self._expires_at = 0.0
        self._loaded = False
        self._is_authoritative = False

    @property
    def active_codes(self) -> frozenset[str] | None:
        if not self._loaded or not self._is_authoritative:
            return None
        return frozenset(code for code, _ in self._entries)

    def clear(self) -> None:
        self._entries = ()
        self._expires_at = 0.0
        self._loaded = False
        self._is_authoritative = False

    async def get_instructions(self, provider: ProviderClient) -> str:
        if self._loaded and self._clock() < self._expires_at:
            return _format_category_instructions(self._entries)
        async with self._lock:
            if self._loaded and self._clock() < self._expires_at:
                return _format_category_instructions(self._entries)
            try:
                result = await asyncio.wait_for(
                    provider.list_service_categories(),
                    timeout=self._timeout_seconds,
                )
            except (TimeoutError, RuntimeError):
                self._cache_failure()
                return ""
            if result.status is not ReadStatus.OK or not result.data:
                if result.status is ReadStatus.EMPTY:
                    self._entries = ()
                    self._expires_at = self._clock() + self._ttl_seconds
                    self._loaded = True
                    self._is_authoritative = True
                else:
                    self._cache_failure()
                return ""
            entries = _extract_active_categories(result.data)
            self._entries = entries
            self._expires_at = self._clock() + self._ttl_seconds
            self._loaded = True
            self._is_authoritative = True
            return _format_category_instructions(entries)

    def _cache_failure(self) -> None:
        self._entries = ()
        self._expires_at = self._clock() + self._failure_ttl_seconds
        self._loaded = True
        self._is_authoritative = False


def _extract_active_categories(
    items: list[dict[str, Any]],
) -> tuple[tuple[str, str], ...]:
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("active", True) is False:
            continue
        raw_code = item.get("code")
        raw_name = item.get("name")
        if not isinstance(raw_code, str) or not isinstance(raw_name, str):
            continue
        code = raw_code.strip()
        name = raw_name.strip()
        if (
            not code
            or not name
            or code in seen
            or not _CATEGORY_CODE_RE.fullmatch(code)
        ):
            continue
        seen.add(code)
        out.append((code, name))
    return tuple(out)


def _is_valid_category(
    clean_category: str, active_codes: frozenset[str] | None
) -> bool:
    if not _CATEGORY_CODE_RE.fullmatch(clean_category):
        return False
    return active_codes is None or clean_category in active_codes


def _format_category_instructions(entries: tuple[tuple[str, str], ...]) -> str:
    if not entries:
        return ""
    lines = "\n".join(f"- {code}: {name}" for code, name in entries)
    return (
        "Active service categories (match the user's intent to an exact uppercase code for "
        "`category` when confident, including numeric-prefixed codes like `24H_REPAIR`):\n"
        "- Handle Vietnamese with or without diacritics (e.g. `ve sinh may lanh`), "
        "English (e.g. `aircon cleaning`), mixed Vietnamese-English (e.g. `tim tho fix may giat`), "
        "and common synonyms (e.g. `bao duong dieu hoa`).\n"
        "- For vague or ambiguous symptom requests (e.g. `máy lạnh không mát`), ask a brief "
        "clarification when needed instead of guessing a single category.\n"
        "- When `category` is matched confidently, prefer leaving `query=None` so "
        "unaccented text or capacity specs (e.g. `1 HP`) do not filter out valid offerings.\n"
        "- When no active category matches, or if this list is unavailable, normalize the user's "
        "phrase into clean keywords and pass it via `query` (never invent a category code).\n"
        + lines
    )


def _offering(
    item: Any, ctx: RunContext[HomeCareContext], category: str | None
) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise TypeError("invalid offering")
    if item.get("active") is not True or item.get("publicationStatus") != "PUBLISHED":
        raise ValueError("unpublished offering")
    item_category = text(item["category"])
    if category and item_category.casefold() != category.casefold():
        raise ValueError("category mismatch")
    price_type = text(item["priceType"])
    base_price = optional_int(item.get("basePrice"))
    return {
        "ref": ctx.deps.refs.issue(ResourceType.OFFERING, UUID(text(item["id"]))),
        "providerRef": ctx.deps.refs.issue(
            ResourceType.PROVIDER, UUID(text(item["providerId"]))
        ),
        "providerName": optional_text(item.get("providerName")),
        "name": text(item["name"]),
        "category": item_category,
        "priceType": price_type,
        "basePrice": None if price_type == "FIXED" else base_price,
        "fixedPriceVnd": base_price if price_type == "FIXED" else None,
        "inspectionFee": optional_int(item.get("inspectionFee")),
        "inspectionFeePolicy": optional_text(item.get("inspectionFeePolicy")),
        "inspectionFeeWarning": optional_text(item.get("inspectionFeeWarning")),
        "durationMinutes": optional_int(item.get("durationMinutes")),
        "providerRatingAvg": optional_float(item.get("providerRatingAvg")),
        "providerReviewCount": optional_int(item.get("providerReviewCount")),
        "priceVersion": nonnegative_int(item["priceVersion"]),
    }


def filter_catalog_read_result(
    result: ReadResult,
    *,
    max_price_vnd: int | None = None,
    min_rating: float | None = None,
    price_keys: tuple[str, ...] = ("fixedPriceVnd", "basePrice", "unitPrice"),
    rating_keys: tuple[str, ...] = ("providerRatingAvg", "ratingAvg"),
) -> ReadResult:
    """Deterministically enforce budget and rating constraints without dropping strict criteria."""
    if result.status != ReadStatus.OK or (max_price_vnd is None and min_rating is None):
        return result
    filtered: list[dict[str, Any]] = []
    for item in result.items:
        if max_price_vnd is not None:
            price = next(
                (
                    item.get(k)
                    for k in price_keys
                    if isinstance(item.get(k), (int, float))
                ),
                None,
            )
            if price is None or price > max_price_vnd:
                continue
        if min_rating is not None:
            rating = next(
                (
                    item.get(k)
                    for k in rating_keys
                    if isinstance(item.get(k), (int, float))
                ),
                None,
            )
            if rating is None or rating < min_rating:
                continue
        filtered.append(item)
    if not filtered:
        return ReadResult(ReadStatus.EMPTY, result.operation)
    return ReadResult(
        ReadStatus.OK,
        result.operation,
        items=tuple(filtered),
        page=result.page,
        total_pages=result.total_pages,
        truncated=result.truncated,
    )


async def search_services(
    ctx: RunContext[HomeCareContext],
    category: str | None = None,
    query: str | None = None,
    provider_ref: str | None = None,
    max_price_vnd: int | None = None,
    min_rating: float | None = None,
    page: int = 1,
    size: int = 20,
) -> str:
    """Browse active published service offerings (1-based ``page``).

    Args:
        category: Optional canonical uppercase category code from the active
            service categories list in your instructions. Never pass Vietnamese
            or free-text phrases here.
        query: Optional free-text search keywords in Vietnamese or English
            (e.g. ``"vệ sinh máy lạnh"``). Use this when the user describes a
            service in natural language or when no category list is available.
        provider_ref: Optional provider reference issued earlier in the turn.
        max_price_vnd: Optional maximum fixed/base price in VND (e.g. 300000).
        min_rating: Optional minimum provider rating average (0.0..5.0, e.g. 4.0).
        page: 1-based page number (default 1).
        size: Page size (1..50, default 20).
    """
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
    provider_id = None
    if provider_ref is not None:
        provider_id = ctx.deps.refs.resolve(
            provider_ref, ResourceType.PROVIDER, ctx.deps.refs.actor_id
        )
        if provider_id is None:
            return ctx.deps.record(ReadResult(ReadStatus.INACCESSIBLE, "services"))
    result = await ctx.deps.clients.provider.search_services(
        clean_category,
        clean_query,
        provider_id,
        page,
        size,
    )
    projected = project_page(
        result,
        "services",
        lambda item: _offering(item, ctx, clean_category),
    )
    if (
        projected.status == ReadStatus.EMPTY
        and clean_category is not None
        and clean_query is not None
    ):
        # Unaccented free-text or specs (e.g. "1 HP") can yield 0 exact matches when combined
        # with an explicit active category; broaden once to the validated category.
        retry_result = await ctx.deps.clients.provider.search_services(
            clean_category,
            None,
            provider_id,
            page,
            size,
        )
        projected = project_page(
            retry_result,
            "services",
            lambda item: _offering(item, ctx, clean_category),
        )
    eff_max_price, eff_min_rating = ctx.deps.resolve_turn_catalog_filters(
        max_price_vnd, min_rating
    )
    projected = filter_catalog_read_result(
        projected,
        max_price_vnd=eff_max_price,
        min_rating=eff_min_rating,
        price_keys=("fixedPriceVnd", "basePrice"),
    )
    return ctx.deps.record(projected)


async def find_eligible_providers(
    ctx: RunContext[HomeCareContext],
    category: str,
    max_price_vnd: int | None = None,
    min_rating: float | None = None,
) -> str:
    """Find qualified offerings for a confirmed area without claiming availability.

    Args:
        category: Required canonical uppercase category code from the active
            service categories list in your instructions (or from a prior
            ``search_services`` result). Never pass Vietnamese or free-text
            phrases here.
        max_price_vnd: Optional maximum service price in VND (e.g. 300000).
        min_rating: Optional minimum provider rating average (0.0..5.0, e.g. 4.0).
    """
    if not isinstance(category, str) or not category.strip():
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "eligible_services"))
    if max_price_vnd is not None and max_price_vnd <= 0:
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "eligible_services"))
    if min_rating is not None and not (0.0 <= min_rating <= 5.0):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "eligible_services"))
    clean_category = category.strip()
    if not _is_valid_category(clean_category, ctx.deps.active_category_codes):
        return ctx.deps.record(ReadResult(ReadStatus.INVALID, "eligible_services"))
    area = ctx.deps.confirmed_area
    if area is None or not (
        (area.province_code or "").strip() or (area.ward_code or "").strip()
    ):
        return ctx.deps.record(ReadResult(ReadStatus.NEED_INPUT, "eligible_services"))
    result = await ctx.deps.clients.provider.find_eligible_services(
        clean_category, area
    )
    projected = project_list(
        result,
        "eligible_services",
        lambda item: _offering(item, ctx, clean_category),
        maximum=100,
    )
    eff_max_price, eff_min_rating = ctx.deps.resolve_turn_catalog_filters(
        max_price_vnd, min_rating
    )
    projected = filter_catalog_read_result(
        projected,
        max_price_vnd=eff_max_price,
        min_rating=eff_min_rating,
        price_keys=("fixedPriceVnd", "basePrice"),
    )
    return ctx.deps.record(projected)


PROVIDER_TOOLS = [search_services, find_eligible_providers]
