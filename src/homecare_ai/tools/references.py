"""Run-local opaque references; Java identifiers never become model arguments."""

from dataclasses import dataclass
from enum import StrEnum
from secrets import token_urlsafe
from uuid import UUID


class ResourceType(StrEnum):
    DEVICE = "device"
    SERVICE_REQUEST = "service_request"
    BOOKING = "booking"
    OFFERING = "offering"
    QUOTATION = "quotation"
    PROVIDER = "provider"
    REVIEW = "review"


@dataclass(frozen=True)
class _Reference:
    resource_type: ResourceType
    resource_id: UUID
    actor_id: str


class ReferenceRegistry:
    """Issue random actor-bound refs that expire with the current run."""

    def __init__(self, actor_id: str) -> None:
        if not actor_id or not actor_id.strip():
            raise ValueError("actor_id is required")
        self._actor_id = actor_id
        self._refs: dict[str, _Reference] = {}

    @property
    def actor_id(self) -> str:
        return self._actor_id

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
