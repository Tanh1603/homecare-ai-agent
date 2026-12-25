"""Repeatable live technical benchmark for HomeCare AI Agent (`multi_agent_1x3`).

Runs paced async `POST /runs` -> `202 Accepted` -> SSE `stream` workloads against a
running Gateway, measures latency/token/delegation counters, and writes:
  - `raw-metrics.csv`
  - `summary.json` (min/median/max; `p95` included only when `n >= 10`)
  - `report.md`

Never prints or persists passwords, JWTs, API keys, or raw image bytes.

Usage (from homecare-ai-agent/):
    uv run --no-sync python scripts/benchmark_live.py --repeats 3 --pace-seconds 15 \\
        --output-dir ./reports/benchmark-run
"""

from __future__ import annotations

import argparse
import base64
import csv
import json
import math
import os
import statistics
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

CSV_FIELDS: tuple[str, ...] = (
    "workload",
    "case_id",
    "repeat",
    "ack_ms",
    "first_status_ms",
    "first_delta_ms",
    "total_ms",
    "http_status",
    "status",
    "reply_kind",
    "requests",
    "input_tokens",
    "output_tokens",
    "delegations",
    "tool_calls",
)


@dataclass(frozen=True)
class BenchmarkCase:
    workload: str
    case_id: str
    prompt: str
    image_glob: str | None = None
    followup_prompt: str | None = None


DEFAULT_CASES: tuple[BenchmarkCase, ...] = (
    BenchmarkCase("PERF-01", "READ-DEVICES", "Nhà tôi đang có những thiết bị nào?"),
    BenchmarkCase(
        "PERF-01",
        "READ-BOOKING",
        "Đơn sửa chữa gần nhất của tôi đang ở trạng thái nào?",
    ),
    BenchmarkCase(
        "PERF-02", "READ-WARRANTY", "Máy lạnh phòng khách còn bảo hành không?"
    ),
    BenchmarkCase(
        "PERF-02",
        "READ-MAINT",
        "Lần bảo dưỡng tiếp theo của máy lạnh là khi nào?",
    ),
    BenchmarkCase("PERF-03", "SEARCH-SERVICE", "Tìm dịch vụ vệ sinh máy lạnh."),
    BenchmarkCase(
        "PERF-04",
        "DIAG-IMAGE",
        "Máy lạnh nhà tôi mát yếu, mở nắp ra thấy như ảnh. Đây là tình trạng gì?",
        image_glob="dirty_ac_filter*.jpg",
        followup_prompt="Vậy tôi nên gọi thợ vệ sinh chuyên sâu hay tự tháo lưới lọc rửa trước?",
    ),
    BenchmarkCase(
        "PERF-05",
        "PLAN-3M",
        "Lập kế hoạch bảo dưỡng tất cả thiết bị trong 3 tháng tới.",
    ),
    BenchmarkCase(
        "PERF-05",
        "PLAN-6M",
        "Lập kế hoạch bảo dưỡng tất cả thiết bị trong 6 tháng tới.",
    ),
)


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, val = stripped.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def aggregate_metric(values: Sequence[float | int | None]) -> dict[str, Any]:
    clean = sorted(float(v) for v in values if v is not None)
    n = len(clean)
    if n == 0:
        return {"n": 0}
    out: dict[str, Any] = {
        "n": n,
        "min": round(clean[0], 1),
        "median": round(statistics.median(clean), 1),
        "max": round(clean[-1], 1),
    }
    if n >= 10:
        idx = max(0, min(n - 1, math.ceil(0.95 * n) - 1))
        out["p95"] = round(clean[idx], 1)
    return out


def summarize_rows(
    rows: Sequence[dict[str, Any]],
    *,
    model: str,
    token_limit: int,
    repeats: int,
    pace_seconds: float,
) -> dict[str, Any]:
    completed = [r for r in rows if r.get("status") == "COMPLETED"]
    workloads = sorted({str(r["workload"]) for r in rows})
    by_workload: dict[str, Any] = {}
    for wl in workloads:
        wl_rows = [r for r in rows if r.get("workload") == wl]
        wl_ok = [r for r in wl_rows if r.get("status") == "COMPLETED"]
        by_workload[wl] = {
            "n": len(wl_rows),
            "completed": len(wl_ok),
            "ack_ms": aggregate_metric([r.get("ack_ms") for r in wl_ok]),
            "first_status_ms": aggregate_metric(
                [r.get("first_status_ms") for r in wl_ok]
            ),
            "first_delta_ms": aggregate_metric(
                [r.get("first_delta_ms") for r in wl_ok]
            ),
            "total_ms": aggregate_metric([r.get("total_ms") for r in wl_ok]),
            "input_tokens": aggregate_metric([r.get("input_tokens") for r in wl_ok]),
            "output_tokens": aggregate_metric([r.get("output_tokens") for r in wl_ok]),
        }
    return {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "architecture": "multi_agent_1x3",
        "model": model,
        "token_limit": token_limit,
        "repeats": repeats,
        "pace_seconds": pace_seconds,
        "total_runs": len(rows),
        "completed_runs": len(completed),
        "overall_ack_ms": aggregate_metric([r.get("ack_ms") for r in completed]),
        "overall_total_ms": aggregate_metric([r.get("total_ms") for r in completed]),
        "by_workload": by_workload,
    }


def render_markdown_report(summary: dict[str, Any]) -> str:
    ack = summary["overall_ack_ms"]
    tot = summary["overall_total_ms"]
    lines = [
        "# HomeCare AI Agent — Technical Benchmark Report",
        "",
        f"- **Generated (UTC):** {summary['generated_at_utc']}",
        f"- **Architecture:** `{summary['architecture']}`",
        f"- **Model:** `{summary['model']}` (token limit: `{summary['token_limit']}`)",
        f"- **Repeats:** `{summary['repeats']}` · **Pacing:** `{summary['pace_seconds']}s`",
        f"- **Completed:** `{summary['completed_runs']} / {summary['total_runs']}`",
        "",
        "> **Note:** `p95` is reported only when a group has `n >= 10` completed runs.",
        "",
        "## Overall (completed runs)",
        "",
        f"- **ACK `202` (ms):** {ack}",
        f"- **Total E2E (ms):** {tot}",
        "",
        "## By workload",
        "",
        "| Workload | n / OK | ACK med (ms) | Total min / med / max (ms) | p95 (ms) | Input tok med |",
        "|---|---:|---:|---|---:|---:|",
    ]
    for wl, data in summary["by_workload"].items():
        t = data["total_ms"]
        a = data["ack_ms"]
        it = data["input_tokens"]
        if t.get("n", 0) == 0:
            lines.append(f"| `{wl}` | {data['n']} / 0 | — | — | — | — |")
            continue
        p95 = t.get("p95", "n<10")
        lines.append(
            f"| `{wl}` | {data['n']} / {data['completed']} | {a['median']} | "
            f"{t['min']} / {t['median']} / {t['max']} | {p95} | {it['median']} |"
        )
    return "\n".join(lines) + "\n"


def _login_supabase(env: dict[str, str], email: str) -> str:
    sb_url = env["DEV_SUPABASE_URL"].rstrip("/")
    sb_key = env["DEV_SUPABASE_PUBLISHABLE_KEY"]
    password = env["DEV_DEMO_USER_PASSWORD"]
    resp = httpx.post(
        f"{sb_url}/auth/v1/token?grant_type=password",
        json={"email": email, "password": password},
        headers={"apikey": sb_key},
        timeout=15.0,
    )
    resp.raise_for_status()
    return str(resp.json()["access_token"])


def _execute_turn(
    client: httpx.Client,
    gateway: str,
    headers: dict[str, str],
    conv_id: str,
    prompt: str,
    *,
    expected_version: int,
    extra: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], int]:
    body: dict[str, Any] = {
        "message_id": str(uuid.uuid4()),
        "expected_version": expected_version,
        "message": prompt,
    }
    if extra:
        body.update(extra)
    t0 = time.perf_counter()
    resp = client.post(
        f"{gateway}/api/v1/ai/conversations/{conv_id}/runs",
        json=body,
        headers=headers,
        timeout=30.0,
    )
    ack_ms = round((time.perf_counter() - t0) * 1000)
    if resp.status_code != 202:
        return {
            "http_status": resp.status_code,
            "ack_ms": ack_ms,
            "status": "HTTP_ERR",
        }, expected_version

    run_id = resp.json()["data"]["run_id"]
    first_status_ms: int | None = None
    first_delta_ms: int | None = None
    with client.stream(
        "GET",
        f"{gateway}/api/v1/ai/conversations/{conv_id}/runs/{run_id}/stream",
        headers=headers,
        timeout=150.0,
    ) as stream:
        cur_ev: str | None = None
        for line in stream.iter_lines():
            if line.startswith("event: "):
                cur_ev = line[7:].strip()
            elif line.startswith("data: "):
                ms = round((time.perf_counter() - t0) * 1000)
                if cur_ev == "status" and first_status_ms is None:
                    first_status_ms = ms
                elif cur_ev == "delta" and first_delta_ms is None:
                    first_delta_ms = ms
                elif cur_ev in {"done", "error", "cancelled"}:
                    break
    total_ms = round((time.perf_counter() - t0) * 1000)
    run = (
        client.get(
            f"{gateway}/api/v1/ai/conversations/{conv_id}/runs/{run_id}",
            headers=headers,
            timeout=20.0,
        )
        .json()
        .get("data")
        or {}
    )
    usage = run.get("usage") or {}
    return {
        "http_status": 202,
        "ack_ms": ack_ms,
        "first_status_ms": first_status_ms,
        "first_delta_ms": first_delta_ms,
        "total_ms": total_ms,
        "status": run.get("status"),
        "reply_kind": run.get("reply_kind"),
        "requests": usage.get("requests"),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "delegations": usage.get("delegations"),
        "tool_calls": usage.get("tool_calls"),
    }, int(run.get("version") or expected_version)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway-url", default="http://127.0.0.1:8080")
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional env file with DEV_SUPABASE_* and DEV_DEMO_USER_PASSWORD (falls back to .env and process env).",
    )
    parser.add_argument("--ai-env-file", type=Path, default=Path(".env"))
    parser.add_argument("--email", default="demo-customer-01@homecare.test")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--pace-seconds", type=float, default=15.0)
    parser.add_argument(
        "--workloads",
        default="",
        help="Comma-separated workload IDs (e.g. PERF-01,PERF-03,PERF-05). Empty = all.",
    )
    parser.add_argument(
        "--images-dir",
        type=Path,
        default=None,
        help="Directory containing AI-generated test fixture images for PERF-04.",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.repeats < 1:
        raise SystemExit("--repeats must be >= 1")
    ai_env = load_env_file(args.ai_env_file) if args.ai_env_file.exists() else {}
    seed_env: dict[str, str] = {**ai_env, **dict(os.environ)}
    if args.env_file is not None:
        seed_env.update(load_env_file(args.env_file))
    model = seed_env.get("LLM_MODEL", "unknown")
    token_limit = int(seed_env.get("AGENT_TOTAL_TOKEN_LIMIT", "20000"))

    selected = {w.strip().upper() for w in args.workloads.split(",") if w.strip()}
    cases = [c for c in DEFAULT_CASES if not selected or c.workload in selected]
    if not cases:
        raise SystemExit("No benchmark cases matched --workloads")

    gateway = args.gateway_url.rstrip("/")
    token = _login_supabase(seed_env, args.email)
    headers = {"Authorization": f"Bearer {token}"}
    rows: list[dict[str, Any]] = []

    with httpx.Client() as client:
        for rep in range(1, args.repeats + 1):
            for case in cases:
                extra: dict[str, Any] | None = None
                if case.image_glob:
                    if args.images_dir is None:
                        continue
                    matches = sorted(args.images_dir.glob(case.image_glob))
                    if not matches:
                        continue
                    raw = matches[0].read_bytes()
                    mime = (
                        "image/jpeg" if raw.startswith(b"\xff\xd8\xff") else "image/png"
                    )
                    extra = {
                        "image_base64": base64.b64encode(raw).decode("ascii"),
                        "image_mime_type": mime,
                    }
                conv_resp = client.post(
                    f"{gateway}/api/v1/ai/conversations",
                    json={},
                    headers=headers,
                    timeout=15.0,
                )
                conv_resp.raise_for_status()
                conv_id = str(conv_resp.json()["data"]["id"])

                metrics, next_ver = _execute_turn(
                    client,
                    gateway,
                    headers,
                    conv_id,
                    case.prompt,
                    expected_version=0,
                    extra=extra,
                )
                row = {
                    "workload": case.workload,
                    "case_id": case.case_id,
                    "repeat": rep,
                    **metrics,
                }
                rows.append(row)
                print(
                    f"[rep {rep}/{args.repeats}] {case.workload} {case.case_id}: "
                    f"status={row['status']} ack={row.get('ack_ms')}ms tot={row.get('total_ms')}ms",
                    flush=True,
                )
                if args.pace_seconds > 0:
                    time.sleep(args.pace_seconds)

                if case.followup_prompt and row.get("status") == "COMPLETED":
                    fu_metrics, _ = _execute_turn(
                        client,
                        gateway,
                        headers,
                        conv_id,
                        case.followup_prompt,
                        expected_version=next_ver,
                    )
                    fu_row = {
                        "workload": "PERF-06",
                        "case_id": f"{case.case_id}-FOLLOWUP",
                        "repeat": rep,
                        **fu_metrics,
                    }
                    rows.append(fu_row)
                    print(
                        f"[rep {rep}/{args.repeats}] PERF-06 {fu_row['case_id']}: "
                        f"status={fu_row['status']} ack={fu_row.get('ack_ms')}ms "
                        f"tot={fu_row.get('total_ms')}ms",
                        flush=True,
                    )
                    if args.pace_seconds > 0:
                        time.sleep(args.pace_seconds)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / "raw-metrics.csv").open(
        "w", newline="", encoding="utf-8"
    ) as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for r in rows:
            writer.writerow(
                {k: "" if r.get(k) is None else r.get(k) for k in CSV_FIELDS}
            )

    summary = summarize_rows(
        rows,
        model=model,
        token_limit=token_limit,
        repeats=args.repeats,
        pace_seconds=args.pace_seconds,
    )
    (args.output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (args.output_dir / "report.md").write_text(
        render_markdown_report(summary), encoding="utf-8"
    )
    print(f"Saved benchmark artifacts to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
