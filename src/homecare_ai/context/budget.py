"""Working-context budget manager: FIFO sliding window, binary stripping, and item index.

Separates persisted audit history (full turns + attachments + ui_blocks in PostgreSQL)
from the compact LLM working context so long conversations stay within token budgets
without hard-refusing the user.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

IMAGE_HISTORY_PLACEHOLDER = (
    "[Người dùng đã gửi 1 hình ảnh thiết bị — không lưu dữ liệu nhị phân]"
)
_DROPPED_HISTORY_PART_KINDS = frozenset(
    {
        "system-prompt",
        "tool-call",
        "tool-return",
        "retry-prompt",
        "builtin-tool-call",
        "builtin-tool-return",
    }
)


def _message_char_size(msg: Mapping[str, Any]) -> int:
    total = 0
    parts = msg.get("parts")
    if isinstance(parts, list):
        for part in parts:
            if not isinstance(part, dict):
                continue
            content = part.get("content")
            if isinstance(content, str):
                total += len(content)
            elif isinstance(content, list):
                for item in content:
                    total += len(item) if isinstance(item, str) else len(str(item))
    return total


def compact_history_messages(
    messages: Any,
    *,
    max_turns: int = 8,
    max_chars_per_part: int = 1600,
    max_total_chars: int = 18_000,
) -> list[dict[str, Any]]:
    """Trim history to recent user/assistant text turns within a fixed character budget.

    Strips raw tool JSON and binary image parts, then applies a FIFO sliding window
    keeping the newest complete turns that fit within ``max_turns`` and ``max_total_chars``
    (always preserving at least the most recent user/assistant pair).
    """
    if not isinstance(messages, list):
        return []
    cleaned: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        parts = msg.get("parts")
        if not isinstance(parts, list):
            continue
        new_parts: list[dict[str, Any]] = []
        for part in parts:
            if not isinstance(part, dict):
                continue
            part_kind = str(part.get("part_kind") or "")
            if part_kind in _DROPPED_HISTORY_PART_KINDS:
                continue
            part_copy = dict(part)
            content = part_copy.get("content")
            if isinstance(content, str):
                if len(content) > max_chars_per_part:
                    part_copy["content"] = (
                        content[: max_chars_per_part - 1].rstrip() + "…"
                    )
            elif isinstance(content, list):
                sanitized_items: list[Any] = []
                for item in content:
                    if isinstance(item, dict) and (
                        item.get("kind") == "binary"
                        or str(item.get("media_type") or "").startswith("image/")
                    ):
                        sanitized_items.append(IMAGE_HISTORY_PLACEHOLDER)
                    elif isinstance(item, str):
                        sanitized_items.append(
                            item[: max_chars_per_part - 1].rstrip() + "…"
                            if len(item) > max_chars_per_part
                            else item
                        )
                    else:
                        sanitized_items.append(item)
                part_copy["content"] = sanitized_items
            new_parts.append(part_copy)
        if not new_parts:
            continue
        msg_copy = dict(msg)
        msg_copy["parts"] = new_parts
        cleaned.append(msg_copy)
    max_messages = max(2, max_turns * 2)
    window = cleaned[-max_messages:]
    budget = max(max_chars_per_part * 2, max_total_chars)
    selected_rev: list[dict[str, Any]] = []
    used_chars = 0
    idx = len(window) - 1
    while idx >= 0:
        chunk_start = max(0, idx - 1) if idx > 0 else 0
        chunk = window[chunk_start : idx + 1]
        chunk_chars = sum(_message_char_size(m) for m in chunk)
        if selected_rev and used_chars + chunk_chars > budget:
            break
        selected_rev.extend(reversed(chunk))
        used_chars += chunk_chars
        idx = chunk_start - 1
    selected_rev.reverse()
    return selected_rev


def strip_binary_parts(messages: Any) -> list[dict[str, Any]]:
    """Replace embedded binary/image content in serialized Pydantic AI history with a text placeholder."""
    if not isinstance(messages, list):
        return []
    cleaned: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        msg_copy = dict(msg)
        parts = msg_copy.get("parts")
        if isinstance(parts, list):
            new_parts: list[Any] = []
            for part in parts:
                if not isinstance(part, dict):
                    new_parts.append(part)
                    continue
                part_copy = dict(part)
                content = part_copy.get("content")
                if isinstance(content, list):
                    part_copy["content"] = [
                        IMAGE_HISTORY_PLACEHOLDER
                        if isinstance(item, dict)
                        and (
                            item.get("kind") == "binary"
                            or str(item.get("media_type") or "").startswith("image/")
                        )
                        else item
                        for item in content
                    ]
                new_parts.append(part_copy)
            msg_copy["parts"] = new_parts
        cleaned.append(msg_copy)
    return cleaned


def build_shown_items_index(
    evidence_refs: list[str], evidence: Mapping[str, Any]
) -> str:
    """Build a compact 1-line numbered index of shown items for #1/#2 follow-up references."""
    entries: list[str] = []
    for ref in evidence_refs:
        rec = evidence.get(ref)
        if rec is None or getattr(rec, "status", None) != "OK":
            continue
        if getattr(rec, "operation", None) not in {
            "services",
            "eligible_services",
            "products",
            "devices",
        }:
            continue
        for item in getattr(rec, "items", [])[:5]:
            if not isinstance(item, dict):
                continue
            label = (
                item.get("title") or item.get("name") or item.get("displayName") or ""
            )
            if isinstance(label, str) and label.strip():
                entries.append(f"#{len(entries) + 1} {label.strip()[:70]}")
            if len(entries) >= 5:
                break
    return f"[Các mục đã hiển thị: {'; '.join(entries)}]" if entries else ""
