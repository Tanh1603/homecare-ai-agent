from uuid import uuid4

from homecare_ai.tools.references import ReferenceRegistry, ResourceType


def test_reference_is_bound_to_resource_type_and_actor() -> None:
    actor_id = "customer-1"
    resource_id = uuid4()
    registry = ReferenceRegistry(actor_id)
    reference = registry.issue(ResourceType.BOOKING, resource_id)

    assert registry.resolve(reference, ResourceType.BOOKING, actor_id) == resource_id
    assert registry.resolve(reference, ResourceType.DEVICE, actor_id) is None
    assert registry.resolve(reference, ResourceType.BOOKING, "customer-2") is None
