"""S2 checkpoint round-trip across processes using disposable PostgreSQL."""

import base64
import json
import subprocess
import sys
from typing import Literal

from pydantic_ai import (
    Agent,
    DeferredToolRequests,
    DeferredToolResults,
    ModelMessagesTypeAdapter,
    RunContext,
)
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

Decision = Literal["approved", "rejected", "expired"]
ACTION_ID = "synthetic-action"
CALL_ID = "synthetic-call"


def sql(container: str, query: str) -> str:
    return subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            container,
            "psql",
            "-X",
            "-qAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
        ],
        input=query,
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()


def run(container: str, decision: Decision, phase: str) -> None:
    executed: list[str] = []

    def model(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        if len(messages) == 1:
            return ModelResponse(
                parts=[ToolCallPart("execute", {"action_id": ACTION_ID}, CALL_ID)]
            )
        return ModelResponse(parts=[TextPart("Resume completed")])

    agent = Agent(FunctionModel(model), output_type=[str, DeferredToolRequests])

    @agent.tool(requires_approval=True)
    def execute(ctx: RunContext[None], action_id: str) -> str:
        assert ctx.tool_call_id == CALL_ID and action_id == ACTION_ID
        executed.append(action_id)
        return action_id

    if phase == "propose":
        result = agent.run_sync("Propose synthetic action")
        assert isinstance(result.output, DeferredToolRequests) and not executed
        (pending,) = result.output.approvals
        assert pending.tool_call_id == CALL_ID
        snapshot = {
            "call_id": pending.tool_call_id,
            "action_id": ACTION_ID,
            "history": json.loads(result.all_messages_json()),
        }
        # Only base64 from this synthetic fixture is interpolated into SQL.
        encoded = base64.b64encode(json.dumps(snapshot).encode()).decode()
        sql(
            container,
            "CREATE TABLE IF NOT EXISTS checkpoint (decision text PRIMARY KEY, data text);",
        )
        sql(container, f"INSERT INTO checkpoint VALUES ('{decision}', '{encoded}');")
        return

    encoded = sql(
        container, f"SELECT data FROM checkpoint WHERE decision='{decision}';"
    )
    snapshot = json.loads(base64.b64decode(encoded, validate=True))
    assert snapshot["action_id"] == ACTION_ID and snapshot["call_id"] == CALL_ID
    history = ModelMessagesTypeAdapter.validate_python(snapshot["history"])
    results = DeferredToolResults(approvals={CALL_ID: decision == "approved"})
    result = agent.run_sync(message_history=history, deferred_tool_results=results)
    assert result.output == "Resume completed"
    assert executed == ([ACTION_ID] if decision == "approved" else [])
    print(
        f"S2 {decision}: recovered original call and action, executions={len(executed)}"
    )


if __name__ == "__main__":
    _, container, decision, phase = sys.argv
    assert container.startswith("homecare-s2-")
    assert decision in ("approved", "rejected", "expired")
    assert phase in ("propose", "resume")
    run(container, decision, phase)
