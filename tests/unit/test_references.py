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


def test_reference_snapshot_exports_and_filters_by_actor() -> None:
    actor_id = "customer-1"
    other_id = "customer-2"
    dev_id = uuid4()
    foreign_id = uuid4()

    source = ReferenceRegistry(actor_id)
    dev_ref = source.issue(ResourceType.DEVICE, dev_id)
    snapshot = source.export()
    snapshot["foreign-ref"] = {
        "type": ResourceType.DEVICE.value,
        "id": str(foreign_id),
        "actor": other_id,
    }

    restored = ReferenceRegistry(actor_id, initial=snapshot)
    assert restored.resolve(dev_ref, ResourceType.DEVICE, actor_id) == dev_id
    assert restored.resolve("foreign-ref", ResourceType.DEVICE, actor_id) is None
    assert restored.resolve("foreign-ref", ResourceType.DEVICE, other_id) is None
