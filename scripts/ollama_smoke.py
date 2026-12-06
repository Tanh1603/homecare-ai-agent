"""Exercise one native tool call and one structured output against local Ollama."""

import asyncio
import json
from ipaddress import ip_address
from urllib.parse import urlsplit

from pydantic import BaseModel
from pydantic_ai import Agent, FunctionToolset, RunContext
from pydantic_ai.usage import RunUsage, UsageLimits

from homecare_ai.agents.model import create_model
from homecare_ai.config import Settings


class SmokeOutput(BaseModel):
    answer: str
    verified: bool


async def run() -> None:
    settings = Settings()
    parsed = urlsplit(str(settings.llm_base_url))
    host = parsed.hostname or ""
    try:
        local = ip_address(host).is_loopback
    except ValueError:
        local = host.casefold() == "localhost"
    if settings.llm_provider != "ollama" or not local:
        raise RuntimeError(
            "This smoke test permits only the configured local Ollama endpoint"
        )

    model = create_model(settings)
    calls = 0
    toolset = FunctionToolset[str](sequential=True)

    @toolset.tool
    async def fixture_lookup(ctx: RunContext[str]) -> str:
        """Return a synthetic fixture value for the local tool-calling smoke test."""
        nonlocal calls
        calls += 1
        return "fixture-marker-731"

    limits = UsageLimits(request_limit=3, total_tokens_limit=1024, tool_calls_limit=1)
    tool_agent = Agent[str, str](
        model,
        deps_type=str,
        toolsets=[toolset],
        model_settings={
            "temperature": 0,
            "max_tokens": 256,
            "timeout": settings.llm_timeout_seconds,
        },
    )
    tool_result = await tool_agent.run(
        "Call fixture_lookup once and include its exact result in your answer.",
        deps="local-smoke",
        usage_limits=limits,
    )
    if calls != 1 or "fixture-marker-731" not in tool_result.output:
        raise RuntimeError("Local Ollama did not complete the required tool call")

    output_agent = Agent[str, SmokeOutput](
        model,
        deps_type=str,
        output_type=SmokeOutput,
        model_settings={
            "temperature": 0,
            "max_tokens": 256,
            "timeout": settings.llm_timeout_seconds,
        },
    )
    output_result = await output_agent.run(
        'Return answer="structured-marker-842" and verified=true.',
        deps="local-smoke",
        usage_limits=UsageLimits(request_limit=2, total_tokens_limit=1024),
    )
    if (
        output_result.output.answer != "structured-marker-842"
        or not output_result.output.verified
    ):
        raise RuntimeError(
            "Local Ollama did not satisfy the structured output contract"
        )

    print(
        json.dumps(
            {
                "provider": settings.llm_provider,
                "model": settings.llm_model,
                "tool_call_count": calls,
                "tool_output": tool_result.output,
                "tool_usage": _usage_summary(tool_result.usage),
                "structured_output": output_result.output.model_dump(),
                "structured_usage": _usage_summary(output_result.usage),
                "external_api_calls": 0,
            },
            ensure_ascii=False,
        )
    )


def _usage_summary(usage: RunUsage) -> dict[str, int]:
    return {
        "requests": usage.requests,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "tool_calls": usage.tool_calls,
    }


if __name__ == "__main__":
    asyncio.run(run())
