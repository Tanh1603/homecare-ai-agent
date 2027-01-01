"""Layer 1: Session Context Hydration & History Context Budget Management."""

from homecare_ai.context.budget import (
    IMAGE_HISTORY_PLACEHOLDER,
    build_shown_items_index,
    compact_history_messages,
    strip_binary_parts,
)
from homecare_ai.context.hydrator import (
    SessionSnapshot,
    area_from_address_row,
    deserialize_confirmed_area,
    hydrate_confirmed_area,
    serialize_confirmed_area,
)

__all__ = [
    "IMAGE_HISTORY_PLACEHOLDER",
    "SessionSnapshot",
    "area_from_address_row",
    "build_shown_items_index",
    "compact_history_messages",
    "deserialize_confirmed_area",
    "hydrate_confirmed_area",
    "serialize_confirmed_area",
    "strip_binary_parts",
]
