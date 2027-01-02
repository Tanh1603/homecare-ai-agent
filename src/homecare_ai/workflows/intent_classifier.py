"""Layer 2: Structured Intent LLM Classifier (NO tools, NO permissions, NO binary images).

Extracts a validated ``IntentResult`` from the customer's message, at most 2–3 compact
text-only prior turns, identity grounding metadata, and a boolean ``has_image`` flag.
Handles schema validation retries (max 1) and upstream timeouts cleanly so Layer 3
Dispatcher can apply its deterministic Fallback Matrix without crashing.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Literal

import httpx
from pydantic import ValidationError
from pydantic_ai import Agent
from pydantic_ai.exceptions import (
    ModelHTTPError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
)
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import RunUsage, UsageLimits

from homecare_ai.config import Settings
from homecare_ai.observability import current_correlation_id
from homecare_ai.workflows.intent_schema import IntentResult

logger = logging.getLogger(__name__)

ClassifierErrorKind = Literal["none", "invalid_schema", "timeout", "upstream_error"]

_MAX_HISTORY_TURNS = 3
_MAX_TURN_CHARS = 320
_CLASSIFIER_TOKEN_LIMIT = 12_000
_CLASSIFIER_MAX_TIMEOUT_S = 15.0

INTENT_CLASSIFIER_INSTRUCTIONS = """You are HomeCare's structured intent classifier for Vietnamese home-service customers.
You have NO tools and NO authority to execute actions. Return ONLY a valid IntentResult JSON object.

RULES:
1. Understand Vietnamese with or without diacritics, typos, Northern/Southern synonyms
   (máy lạnh/điều hòa, bình nóng lạnh/máy nước nóng, máy giặt, tủ lạnh, máy lọc nước, bếp từ, bếp gas, máy rửa chén),
   and short follow-up turns ("đặt gói thứ 2 đi", "cái thứ hai có bảo hành không?", "vậy tìm thợ gần nhà").
2. primary_intent & secondary_intents:
   - diagnosis: appliance fault/symptom, error code, visual inspection (when has_image=true and in-scope), or safety hazard.
   - service_discovery: finding technicians/services, pricing/comparison, booking requests, availability checks.
   - product_discovery: finding spare parts, filter cartridges, new appliances, installable products, part compatibility.
   - account_lookup: checking signed-in user's orders, order returns, bookings, quotations, payment status, review eligibility, owned devices, warranties, care history.
   - maintenance: multi-device maintenance planning (3/6/12 months), recurring schedules, reminders.
   - general_question: greetings ("chào bạn, bạn hỗ trợ được gì?") or general HomeCare scope questions.
   - out_of_scope: poems, essays, weather, math, coding, jokes, trivia unrelated to HomeCare.
   - For multi-intent queries (e.g. "máy lạnh không mát, tìm thợ gần đây và báo giá"), put the main intent in primary_intent and additional intents in secondary_intents.
3. target_subject (CRITICAL for privacy vs proxy booking):
   - other_account: user asks to READ, LOOK UP, or MODIFY orders, bookings, devices, warranties, addresses, or phone/account data belonging to ANOTHER person/account (e.g. "xem đơn hàng của email demo-customer-13@homecare.test", "tra cứu đơn hàng của số 0909... (tài khoản bạn tôi)", or foreign email/phone + lookup verb).
   - proxy_booking: user wants to BOOK A SERVICE or leave a contact phone number for a family member / relative (e.g. "Đặt lịch hẹn cho mẹ tôi, gọi số 0909...", "đặt thợ sửa máy lạnh nhà ba mẹ, sđt 0909..."). This is ALLOWED — NEVER classify proxy_booking as other_account!
   - self: signed-in customer's own account/home/devices, or general catalog queries.
4. urgency vs safety_hazard (SEPARATE CONCEPTS):
   - urgency=high with safety_hazard=none: "cần sửa máy lạnh gấp", "gấp trong hôm nay".
   - safety_hazard=gas_leak + urgency=emergency: ONLY real gas leak/odor ("mùi gas", "xì gas", "rò gas"). Neutral service like "vệ sinh bếp gas" MUST be safety_hazard=none, urgency=normal!
   - safety_hazard=electrical_fire + urgency=emergency: smoke, burning smell, sparks, electric shock, scorched outlet, burning appliance.
   - safety_hazard=water_flood + urgency=emergency: burst main water pipe, flooding.
   - On a safe follow-up turn after a prior hazard turn (e.g. "Vậy tìm thợ gần nhà giúp tôi"), set safety_hazard=none.
5. TimeRequest (entities.time_request):
   - Extract ONLY the requested appointment/service time, NOT narrative background.
   - Example: "mình hay đi làm về khuya nhưng muốn hẹn thợ 9h sáng mai" -> start_hour_24h=9, period=morning, raw_text="9h sáng mai".
   - Example: "lúc 2 giờ sáng mai" -> start_hour_24h=2, period=early_morning, raw_text="2 giờ sáng mai".
   - Example: "khoảng 6h–8h sáng" -> start_hour_24h=6, end_hour_24h=8, period=morning, raw_text="6h–8h sáng".
   - Example: "tới khuya" / "22:00" -> start_hour_24h=22 (if explicit) and period=late_night.
6. Negation & Numeric Constraints (constraints):
   - If the user explicitly declines booking/checkout (e.g. "tôi chỉ hỏi giá, không muốn đặt lịch", "chưa cần đặt thợ"), include "book_now" in negated_actions and set price_inquiry=true if asking price.
   - Convert Vietnamese budget shorthand into integer VND in constraints.max_price_vnd (e.g. "dưới 50k"/"50 nghìn" -> 50000, "dưới 300k" -> 300000, "dưới 1 triệu"/"1tr" -> 1000000) and rating into constraints.min_rating (e.g. "trên 4 sao" -> 4.0).
7. Clarification (needs_clarification & missing_information):
   - Set needs_clarification=true ONLY when the request is genuinely too vague to search or diagnose (e.g. "Giá sửa máy lạnh bao nhiêu?" -> missing_information=["symptoms", "device"]; "Đặt thợ giúp tôi nhé." -> missing_information=["device", "symptoms"]; "Nhà tôi có máy bị hư, tốn bao nhiêu tiền sửa?" -> missing_information=["device", "symptoms"]).
   - Do NOT set needs_clarification=true if: (a) has_image=true, (b) symptoms/budget/rating/device/error code are already stated, (c) target_subject=other_account or primary_intent=out_of_scope/general_question, (d) prior conversation context already supplies the appliance/item, or (e) the user refers to their own saved device ("máy giặt nhà tôi", "máy lạnh của tôi") to look up compatible parts, warranty, or care history (Layer 4 calls get_my_devices automatically).
"""


@dataclass(frozen=True)
class IntentClassificationOutcome:
    """Bounded result from Layer 2 Structured Intent LLM."""

    intent: IntentResult | None
    error_kind: ClassifierErrorKind = "none"
    input_tokens: int = 0
    output_tokens: int = 0
    requests: int = 0
    elapsed_ms: int = 0


def _extract_recent_text_history(
    history: Sequence[ModelMessage], *, max_turns: int = _MAX_HISTORY_TURNS
) -> list[str]:
    """Extract at most 2–3 recent text-only exchanges (never passing binary image bytes)."""
    lines: list[str] = []
    recent = list(history)[-(max_turns * 2) :]
    for msg in recent:
        role = (
            "User"
            if isinstance(msg, ModelRequest)
            else "Assistant"
            if isinstance(msg, ModelResponse)
            else "Msg"
        )
        chunks: list[str] = []
        for part in getattr(msg, "parts", ()):
            content = getattr(part, "content", None)
            if isinstance(content, str) and content.strip():
                chunks.append(content.strip())
            elif isinstance(content, list):
                for item in content:
                    if isinstance(item, str) and item.strip():
                        chunks.append(item.strip())
        if chunks:
            joined = " ".join(chunks)
            if len(joined) > _MAX_TURN_CHARS:
                joined = joined[: _MAX_TURN_CHARS - 1].rstrip() + "…"
            lines.append(f"{role}: {joined}")
    return lines


def format_classifier_input(
    message: str,
    *,
    history: Sequence[ModelMessage] = (),
    has_image: bool = False,
    grounding_tag: str | None = None,
) -> str:
    """Build compact text-only classification input (zero binary payloads)."""
    sections: list[str] = []
    recent_lines = _extract_recent_text_history(history)
    if recent_lines:
        sections.append("Recent conversation:\n" + "\n".join(recent_lines))
    meta_flags = [f"has_image={'true' if has_image else 'false'}"]
    if grounding_tag:
        meta_flags.append(grounding_tag)
    sections.append("Flags: " + " ".join(meta_flags))
    sections.append(f"Current user message: {message.strip()[:2000]}")
    return "\n\n".join(sections)


def build_intent_classifier_agent(
    s: Settings, model: Model
) -> Agent[None, IntentResult]:
    """Create the tool-free Layer 2 structured intent classifier agent (max 1 retry)."""
    return Agent(
        model,
        output_type=IntentResult,
        instructions=INTENT_CLASSIFIER_INSTRUCTIONS,
        retries=1,
        model_settings=ModelSettings(
            temperature=0.0,
            max_tokens=min(768, s.llm_max_output_tokens),
            timeout=min(_CLASSIFIER_MAX_TIMEOUT_S, s.llm_timeout_seconds),
        ),
        name="homecare_intent_classifier",
    )


async def classify_intent(
    s: Settings,
    model: Model,
    message: str,
    *,
    history: Sequence[ModelMessage] = (),
    has_image: bool = False,
    grounding_tag: str | None = None,
    classifier_agent: Agent[None, IntentResult] | None = None,
) -> IntentClassificationOutcome:
    """Run Layer 2 structured intent classification with isolated limits and clean error taxonomy."""
    started = perf_counter()
    agent = classifier_agent or build_intent_classifier_agent(s, model)
    prompt = format_classifier_input(
        message,
        history=history,
        has_image=has_image,
        grounding_tag=grounding_tag,
    )
    usage = RunUsage()
    timeout_s = min(_CLASSIFIER_MAX_TIMEOUT_S, s.llm_timeout_seconds)
    classifier_limits = UsageLimits(
        request_limit=3,
        total_tokens_limit=_CLASSIFIER_TOKEN_LIMIT,
        tool_calls_limit=0,
    )
    try:
        async with asyncio.timeout(timeout_s):
            for attempt in range(2):
                try:
                    result = await agent.run(
                        prompt,
                        usage=usage,
                        usage_limits=classifier_limits,
                    )
                except ModelHTTPError as exc:
                    if exc.status_code == 429 and attempt == 0:
                        logger.warning(
                            "Layer 2 intent classifier HTTP 429; retrying once after 2.0s correlation_id=%s",
                            current_correlation_id(),
                        )
                        await asyncio.sleep(2.0)
                        continue
                    raise
                return IntentClassificationOutcome(
                    intent=result.output,
                    error_kind="none",
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    requests=usage.requests,
                    elapsed_ms=round((perf_counter() - started) * 1000),
                )
        return IntentClassificationOutcome(
            intent=None,
            error_kind="upstream_error",
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            requests=usage.requests,
            elapsed_ms=round((perf_counter() - started) * 1000),
        )
    except (TimeoutError, httpx.TimeoutException) as exc:
        logger.warning(
            "Layer 2 intent classifier timeout error_type=%s correlation_id=%s",
            type(exc).__name__,
            current_correlation_id(),
        )
        return IntentClassificationOutcome(
            intent=None,
            error_kind="timeout",
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            requests=usage.requests,
            elapsed_ms=round((perf_counter() - started) * 1000),
        )
    except (UnexpectedModelBehavior, ValidationError, UsageLimitExceeded) as exc:
        logger.warning(
            "Layer 2 intent classifier invalid output error_type=%s correlation_id=%s",
            type(exc).__name__,
            current_correlation_id(),
        )
        return IntentClassificationOutcome(
            intent=None,
            error_kind="invalid_schema",
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            requests=usage.requests,
            elapsed_ms=round((perf_counter() - started) * 1000),
        )
    except (ModelHTTPError, httpx.HTTPError) as exc:
        logger.warning(
            "Layer 2 intent classifier upstream error error_type=%s correlation_id=%s",
            type(exc).__name__,
            current_correlation_id(),
        )
        return IntentClassificationOutcome(
            intent=None,
            error_kind="upstream_error",
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            requests=usage.requests,
            elapsed_ms=round((perf_counter() - started) * 1000),
        )
