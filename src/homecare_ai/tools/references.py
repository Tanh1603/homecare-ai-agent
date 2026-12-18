"""Run-local opaque references; Java identifiers never become model arguments."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from secrets import token_urlsafe
from uuid import UUID


class ResourceType(StrEnum):
    DEVICE = "device"
    MAINTENANCE_SCHEDULE = "maintenance_schedule"
    SERVICE_REQUEST = "service_request"
    BOOKING = "booking"
    OFFERING = "offering"
    QUOTATION = "quotation"
    PROVIDER = "provider"
    REVIEW = "review"
    PRODUCT = "product"
    ORDER = "order"
    ORDER_RETURN = "order_return"


@dataclass(frozen=True)
class _Reference:
    resource_type: ResourceType
    resource_id: UUID
    actor_id: str


class ReferenceRegistry:
    """Issue random actor-bound refs, optionally seeded from conversation state."""

    def __init__(
        self,
        actor_id: str,
        initial: Mapping[str, Mapping[str, str]] | None = None,
    ) -> None:
        if not actor_id or not actor_id.strip():
            raise ValueError("actor_id is required")
        self._actor_id = actor_id
        self._refs: dict[str, _Reference] = {}
        if initial:
            self.load_snapshot(initial)

    @property
    def actor_id(self) -> str:
        return self._actor_id

    def load_snapshot(self, snapshot: Mapping[str, Mapping[str, str]] | None) -> None:
        if not snapshot:
            return
        for ref, raw in snapshot.items():
            if (
                ref in self._refs
                or not isinstance(ref, str)
                or not isinstance(raw, Mapping)
                or raw.get("actor") != self._actor_id
            ):
                continue
            try:
                rtype = ResourceType(raw["type"])
                rid = UUID(raw["id"])
            except (KeyError, ValueError, TypeError):
                continue
            self._refs[ref] = _Reference(rtype, rid, self._actor_id)

    def export(self, limit: int = 200) -> dict[str, dict[str, str]]:
        items = list(self._refs.items())[-max(1, limit) :]
        return {
            ref: {
                "type": entry.resource_type.value,
                "id": str(entry.resource_id),
                "actor": entry.actor_id,
            }
            for ref, entry in items
        }

    def issue(
        self,
        resource_type: ResourceType,
        resource_id: UUID,
    ) -> str:
        if not isinstance(resource_id, UUID):
            raise TypeError("resource_id must be a UUID")
        ref = token_urlsafe(24)
        self._refs[ref] = _Reference(resource_type, resource_id, self._actor_id)
        return ref

    def resolve(
        self, ref: str, resource_type: ResourceType, actor_id: str
    ) -> UUID | None:
        entry = self._refs.get(ref)
        if (
            entry is None
            or entry.resource_type is not resource_type
            or entry.actor_id != actor_id
            or actor_id != self._actor_id
        ):
            return None
        return entry.resource_id
