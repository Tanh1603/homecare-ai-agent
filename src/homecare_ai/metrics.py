"""In-process SLO metrics registry and conservative LLM cost estimator."""

from __future__ import annotations

import threading
from collections import defaultdict
from dataclasses import dataclass

# Conservative per-1M-token USD pricing table (fallback used for unknown models).
_MODEL_PRICING_PER_1M_USD: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3.1-flash-lite": (0.10, 0.40),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.0-flash": (0.10, 0.40),
    "gpt-4o-mini": (0.15, 0.60),
}
_DEFAULT_PRICING_PER_1M_USD: tuple[float, float] = (0.15, 0.60)


def estimate_cost_usd(
    input_tokens: int, output_tokens: int, model: str | None = None
) -> float:
    """Return rounded estimated USD cost for token accounting (never negative)."""
    in_tok = max(0, input_tokens)
    out_tok = max(0, output_tokens)
    if in_tok == 0 and out_tok == 0:
        return 0.0
    key = (model or "").strip().lower()
    in_rate, out_rate = _MODEL_PRICING_PER_1M_USD.get(key, _DEFAULT_PRICING_PER_1M_USD)
    cost = (in_tok * in_rate + out_tok * out_rate) / 1_000_000.0
    return round(cost, 6)


@dataclass
class _LatencySummary:
    count: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0

    def observe(self, ms: float) -> None:
        val = max(0.0, float(ms))
        self.count += 1
        self.total_ms += val
        self.max_ms = max(self.max_ms, val)


class MetricsRegistry:
    """Thread-safe Prometheus/OTel-compatible metrics store for AI-Agent SLOs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, int] = defaultdict(int)
        self._gauges: dict[str, float] = {}
        self._latencies: dict[str, _LatencySummary] = defaultdict(_LatencySummary)

    def inc(self, name: str, amount: int = 1, **labels: str) -> None:
        key = _metric_key(name, labels)
        with self._lock:
            self._counters[key] += amount

    def set_gauge(self, name: str, value: float, **labels: str) -> None:
        key = _metric_key(name, labels)
        with self._lock:
            self._gauges[key] = float(value)

    def observe_ms(self, name: str, ms: float, **labels: str) -> None:
        key = _metric_key(name, labels)
        with self._lock:
            self._latencies[key].observe(ms)

    def counter(self, name: str, **labels: str) -> int:
        key = _metric_key(name, labels)
        with self._lock:
            return self._counters.get(key, 0)

    def gauge(self, name: str, **labels: str) -> float:
        key = _metric_key(name, labels)
        with self._lock:
            return self._gauges.get(key, 0.0)

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "counters": dict(self._counters),
                "gauges": dict(self._gauges),
                "latencies": {
                    k: {
                        "count": v.count,
                        "avg_ms": round(v.total_ms / v.count, 2) if v.count else 0.0,
                        "max_ms": round(v.max_ms, 2),
                    }
                    for k, v in self._latencies.items()
                },
            }

    def render_prometheus(self) -> str:
        lines: list[str] = []
        with self._lock:
            for key, val in sorted(self._counters.items()):
                lines.append(f"homecare_ai_{key} {val}")
            for key, val in sorted(self._gauges.items()):
                lines.append(f"homecare_ai_{key} {val:.3f}")
            for key, summary in sorted(self._latencies.items()):
                lines.append(f"homecare_ai_{key}_count {summary.count}")
                lines.append(f"homecare_ai_{key}_sum {summary.total_ms:.2f}")
                lines.append(f"homecare_ai_{key}_max {summary.max_ms:.2f}")
        return "\n".join(lines) + ("\n" if lines else "")

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._latencies.clear()


def _metric_key(name: str, labels: dict[str, str]) -> str:
    if not labels:
        return name
    encoded = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
    return f"{name}{{{encoded}}}"


METRICS = MetricsRegistry()
