import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from pydantic_ai import FunctionToolset
from pydantic_ai.models.test import TestModel

from homecare_ai.agents.context import HomeCareContext
from homecare_ai.agents.runtime import build_agent, build_worker, worker_instructions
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
    }
    assert set(toolsets["device_reads"].tools) == {
        "get_my_devices",
        "get_device_details",
        "get_care_history",
        "check_warranty",
    }
    assert set(toolsets["lifecycle_reads"].tools) == set(
        toolsets["all_reads"].tools
    ) - set(toolsets["device_reads"].tools) - {
        "search_services",
        "find_eligible_providers",
    }


def test_primary_agent_conditions_share_the_full_native_read_toolset() -> None:
    settings = Settings.model_construct()
    agents = [
        build_agent(settings, TestModel(), condition) for condition in ("B", "C", "D")
    ]

    names = []
    for agent in agents:
        toolset = next(
            item
            for item in agent.toolsets
            if isinstance(item, FunctionToolset) and item.id == "homecare-all-reads"
        )
        names.append(set(toolset.tools))

    assert names[0] == names[1] == names[2]


def test_c_and_d_workers_use_the_same_tools_and_only_change_role_instructions() -> None:
    settings = Settings.model_construct()
    registrations = build_toolsets()
    model = TestModel()

    for role, key in (("device", "device_reads"), ("lifecycle", "lifecycle_reads")):
        generalist = worker_instructions("C", role)
        specialist = worker_instructions("D", role)
        assert generalist != specialist
        c_worker = build_worker(settings, model, "C", role, registrations)
        d_worker = build_worker(settings, model, "D", role, registrations)
        assert c_worker.name == d_worker.name
        assert c_worker.output_type == d_worker.output_type
        assert [toolset.id for toolset in c_worker.toolsets] == [
            toolset.id for toolset in d_worker.toolsets
        ]
        c_toolset, d_toolset = c_worker.toolsets[0], d_worker.toolsets[0]
        assert isinstance(c_toolset, FunctionToolset)
        assert isinstance(d_toolset, FunctionToolset)
        assert set(c_toolset.tools) == set(d_toolset.tools)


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
        result = await build_agent(Settings.model_construct(), model, "B").run(
            "Check my devices", deps=deps
        )

    assert result.output.kind == "unavailable"
    assert deps.calls == 1
    assert len(deps.evidence) == 1
