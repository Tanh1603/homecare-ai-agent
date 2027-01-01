"""Layer 4: Server-Owned Presentation Composer (Single Source of Truth for Web & Android)."""

from homecare_ai.presentation.card_builders import enrich_ui_blocks
from homecare_ai.presentation.composer import compose_lead_text, compose_quick_replies
from homecare_ai.presentation.formatter import (
    VI_ENUM_LABELS,
    badge_variant_for_status,
    format_vn_datetime,
    format_vnd,
    safe_enum_label,
)

__all__ = [
    "VI_ENUM_LABELS",
    "badge_variant_for_status",
    "compose_lead_text",
    "compose_quick_replies",
    "enrich_ui_blocks",
    "format_vn_datetime",
    "format_vnd",
    "safe_enum_label",
]
