"""Trusted per-run dependencies; none of these values come from model arguments."""

import json
from dataclasses import dataclass, field
from secrets import token_urlsafe
from typing import Any

from homecare_ai.clients.homecare import ConfirmedArea, HomeCareClients
from homecare_ai.tools.evidence import ReadResult
from homecare_ai.tools.references import ReferenceRegistry


@dataclass
class HomeCareContext:
    clients: HomeCareClients
    refs: ReferenceRegistry
    confirmed_area: ConfirmedArea | None = None
    prior_usage: dict[str, int] = field(default_factory=dict)
    evidence: dict[str, ReadResult] = field(default_factory=dict)
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    delegations: list[dict[str, Any]] = field(default_factory=list)

    @property
    def calls(self) -> int:
        return self.clients.calls

    def record(self, result: ReadResult) -> str:
        evidence_ref = token_urlsafe(18)
        items = tuple(_bound(item) for item in result.items[:20])
        truncated = result.truncated or len(result.items) > len(items)
        bounded = ReadResult(
            result.status,
            result.operation,
            items,
            result.page,
            result.total_pages,
            result.trace_id,
            truncated,
            result.retries,
            result.latency_ms,
        )
        self.evidence[evidence_ref] = bounded
        if len(self.tool_events) < 50:
            self.tool_events.append(
                {
                    "operation": bounded.operation,
                    "status": bounded.status.value,
                    "item_count": len(bounded.items),
                    "retries": bounded.retries,
                    "latency_ms": bounded.latency_ms,
                    "trace_id": bounded.trace_id,
                    "truncated": bounded.truncated,
                }
            )
        return json.dumps(
            {
                "evidence_ref": evidence_ref,
                "status": bounded.status.value,
                "operation": bounded.operation,
                "items": bounded.items,
                "page": bounded.page,
                "total_pages": bounded.total_pages,
                "truncated": bounded.truncated,
            },
            ensure_ascii=False,
        )

    def record_delegation(self, step: str, status: str, usable: bool) -> None:
        if len(self.delegations) < 30:
            self.delegations.append({"step": step, "status": status, "usable": usable})


def _bound(value: Any) -> Any:
    if isinstance(value, str):
        return value[:500]
    if isinstance(value, list):
        return [_bound(item) for item in value[:20]]
    if isinstance(value, dict):
        return {key: _bound(item) for key, item in list(value.items())[:30]}
    return value
