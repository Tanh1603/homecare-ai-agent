"""S1/S3 engineering validation with synthetic responses and no provider access."""

import json
from importlib.metadata import version
from typing import Literal

from pydantic import BaseModel, ValidationError
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RequestUsage, RunUsage, UsageLimits


class Result(BaseModel):
    outcome: Literal["found"]


def response(tool: str, arguments: dict[str, str]) -> ModelResponse:
    return ModelResponse(
        parts=[ToolCallPart(tool, arguments)],
        usage=RequestUsage(input_tokens=10, output_tokens=5),
    )


def run_case(
    instructions: str, cap: int
) -> tuple[RunUsage, list[tuple[str, ...]], int]:
    schemas: list[tuple[str, ...]] = []
    attempts = 0
    usage = RunUsage()
    limits = UsageLimits(total_tokens_limit=cap)

    def worker_reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        schemas.append(
            tuple(
                json.dumps(tool.parameters_json_schema, sort_keys=True)
                for tool in info.function_tools
            )
        )
        if len(messages) <= 3:
            return response("find", {"device": "synthetic-device"})
        return response(info.output_tools[0].name, {"outcome": "found"})

    worker = Agent(
        FunctionModel(worker_reply), instructions=instructions, output_type=Result
    )

    @worker.tool_plain
    def find(device: str) -> str:
        nonlocal attempts
        attempts += 1
        assert device == "synthetic-device"
        if attempts == 1:
            raise ModelRetry("Retry the synthetic read once.")
        return device

    def primary_reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        schemas.append(
            tuple(
                json.dumps(tool.parameters_json_schema, sort_keys=True)
                for tool in info.function_tools
            )
        )
        if len(messages) == 1:
            return response("device_context", {"question": "inspect device"})
        return response(
            info.output_tools[0].name,
            {"outcome": "bad" if len(messages) == 3 else "found"},
        )

    primary = Agent(FunctionModel(primary_reply), output_type=Result)

    @primary.tool
    async def device_context(ctx: RunContext[None], question: str) -> Result:
        result = await worker.run(question, usage=ctx.usage, usage_limits=limits)
        return result.output

    try:
        result = primary.run_sync("Synthetic lookup", usage=usage, usage_limits=limits)
    except UsageLimitExceeded:
        assert cap < 90
    else:
        assert result.output == Result(outcome="found")
        assert cap >= 90
    return usage, schemas, attempts


if __name__ == "__main__":
    print("pydantic-ai-slim", version("pydantic-ai-slim"))
    try:
        Result.model_validate({"outcome": "bad"})
    except ValidationError:
        pass
    else:
        raise AssertionError("Invalid output fixture must be rejected")

    generalist = run_case("Generalist worker", 100)
    specialist = run_case("Device specialist worker", 100)
    assert generalist == specialist
    usage, schemas, attempts = generalist
    assert (
        usage.requests == 6 and usage.input_tokens == 60 and usage.output_tokens == 30
    )
    assert attempts == 2 and len(schemas) == 6 and len(set(schemas)) == 2
    print("S1: typed lookup, delegation, output retry and matching tool schemas passed")
    print("S3: requests=6, input=60, output=30, read attempts=2")
    exhausted, _, attempts = run_case("Generalist worker", 30)
    assert exhausted.requests == 3 and exhausted.total_tokens == 45 and attempts == 1
    print(f"S3: cap=30 stopped after {exhausted.total_tokens} metered tokens")
