import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from pydantic_ai import FunctionToolset
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.runtime import (
    ARCHITECTURE_ID,
    build_agent,
    build_specialist,
    manifest,
    run_turn,
)
from homecare_ai.clients.homecare import HomeCareClient, HomeCareClients
from homecare_ai.config import Settings
from homecare_ai.tools.references import ReferenceRegistry
from homecare_ai.tools.toolsets import build_toolsets


def test_native_toolsets_preserve_shared_business_capabilities() -> None:
    toolsets = build_toolsets()

    assert all(isinstance(toolset, FunctionToolset) for toolset in toolsets.values())
    assert set(toolsets["all_reads"].tools) == {
        "get_my_devices",
        "get_device_details",
        "get_care_history",
        "check_warranty",
        "get_maintenance_schedules",
        "search_services",
        "find_eligible_providers",
        "list_service_requests",
        "get_service_request",
        "list_quotations",
        "list_bookings",
        "get_booking",
        "list_revised_quotations",
        "get_payment_summary",
        "check_review_eligibility",
        "get_service_review",
        "search_products",
        "check_part_compatibility",
        "list_my_orders",
        "get_order_details",
        "list_order_returns",
    }
    assert set(toolsets["device_reads"].tools) == {
        "get_my_devices",
        "get_device_details",
        "get_care_history",
        "check_warranty",
        "get_maintenance_schedules",
    }
    assert set(toolsets["service_lifecycle_reads"].tools) == (
        set(toolsets["all_reads"].tools) - set(toolsets["device_reads"].tools)
    )


def test_fixed_multi_agent_1x3_orchestrator_and_specialists() -> None:
    settings = Settings.model_construct()
    registrations = build_toolsets()
    model = TestModel()

    orchestrator = build_agent(settings, model)
    assert orchestrator.name == "homecare_orchestrator"
    assert any(
        isinstance(item, FunctionToolset) and item.id == "homecare-all-reads"
        for item in orchestrator.toolsets
    )

    m = manifest(settings)
    assert m["architecture"] == ARCHITECTURE_ID
    assert set(m["specialists"]) == {"diagnostic", "maintenance", "service_lifecycle"}
    assert m["specialists"]["diagnostic"]["tools"] == []
    assert len(m["specialists"]["maintenance"]["tools"]) == 5
    assert len(m["specialists"]["service_lifecycle"]["tools"]) == 16

    for role in ("diagnostic", "maintenance", "service_lifecycle"):
        spec = build_specialist(settings, model, role, registrations)
        assert spec.name == m["specialists"][role]["name"]


@pytest.mark.asyncio
async def test_native_toolset_runs_with_test_model_without_external_provider() -> None:
    async def respond(_: Request) -> Response:
        return Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [],
                    "pagination": {
                        "page": 1,
                        "size": 20,
                        "totalItems": 0,
                        "totalPages": 0,
                    },
                },
            },
        )

    model = TestModel(
        call_tools=["get_my_devices"],
        custom_output_args={"kind": "unavailable", "evidence_refs": []},
    )
    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        result = await build_agent(Settings.model_construct(), model).run(
            "Check my devices", deps=deps
        )

    assert result.output.kind == "unavailable"
    assert deps.calls == 1
    assert len(deps.evidence) == 1


@pytest.mark.asyncio
async def test_cd_delegation_recovers_invalid_worker_and_enforces_prior_budget() -> (
    None
):
    async def respond(_: Request) -> Response:
        return Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [],
                    "pagination": {
                        "page": 1,
                        "size": 20,
                        "totalItems": 0,
                        "totalPages": 0,
                    },
                },
            },
        )

    def delegate_and_answer(
        messages: list[ModelMessage], info: AgentInfo
    ) -> ModelResponse:
        # Both primary and worker run through this model function cleanly by inspecting final_result / tool names
        tool_names = {t.name for t in info.function_tools}
        if "delegate_service_lifecycle" in tool_names:
            if not any(
                part.part_kind == "tool-return"
                for msg in messages
                for part in msg.parts
            ):
                return ModelResponse(
                    parts=[
                        ToolCallPart(
                            tool_name="delegate_service_lifecycle",
                            args={"question": "Kiểm tra dịch vụ"},
                            tool_call_id="call-service-1",
                        )
                    ]
                )
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="final_result",
                        args={"kind": "unavailable", "evidence_refs": []},
                        tool_call_id="call-final-1",
                    )
                ]
            )
        # Worker tries to invent an unowned evidence_ref -> output_validator fails -> primary records unavailable safely
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name="final_result",
                    args={
                        "status": "ok",
                        "summary_vi": "Giả mạo ref",
                        "evidence_refs": ["forged-ref"],
                    },
                    tool_call_id="call-worker-final",
                )
            ]
        )

    from homecare_ai.workflows.intent_classifier import IntentClassificationOutcome
    from homecare_ai.workflows.intent_schema import IntentName, IntentResult

    async def _stub_discovery_classifier(
        *args: object, **kwargs: object
    ) -> IntentClassificationOutcome:
        return IntentClassificationOutcome(
            intent=IntentResult(primary_intent=IntentName.SERVICE_DISCOVERY)
        )

    async with AsyncClient(
        transport=MockTransport(respond), base_url="https://gateway.test"
    ) as http:
        deps = HomeCareContext(
            HomeCareClients(HomeCareClient(http)), ReferenceRegistry("customer-1")
        )
        turn = await run_turn(
            Settings.model_construct(),
            FunctionModel(delegate_and_answer),
            deps,
            "Tìm thợ sửa máy lạnh",
            [],
            intent_classifier=_stub_discovery_classifier,
        )
        assert turn.failed is False
        assert turn.usage["delegations"] == 1
        assert turn.usage["delegations_usable"] == 0

        # Nested worker obeys remaining cross-turn prior_usage budget limit
        tight = Settings.model_construct(
            agent_request_limit=2,
            agent_total_token_limit=20000,
            agent_tool_call_limit=20,
        )
        prior = {"requests": 1, "total_tokens": 0, "tool_calls": 0}
        deps2 = HomeCareContext(
            HomeCareClients(HomeCareClient(http)),
            ReferenceRegistry("customer-1"),
            prior_usage=prior,
        )
        turn_over_budget = await run_turn(
            tight,
            FunctionModel(delegate_and_answer),
            deps2,
            "Tìm thợ tiếp",
            [],
            prior_usage=prior,
            intent_classifier=_stub_discovery_classifier,
        )
        assert turn_over_budget.failed is True
        assert turn_over_budget.usage["error_type"] == "UsageLimitExceeded"
