"""Unit tests for scripts/benchmark_live.py aggregation and report rendering."""

from scripts.benchmark_live import (
    aggregate_metric,
    build_parser,
    render_markdown_report,
    summarize_rows,
)


def test_aggregate_metric_omits_p95_below_ten_samples() -> None:
    small = aggregate_metric([100, 200, 300, 400, 500])
    assert small == {"n": 5, "min": 100.0, "median": 300.0, "max": 500.0}
    assert "p95" not in small

    assert aggregate_metric([None]) == {"n": 0}


def test_aggregate_metric_includes_p95_at_ten_or_more_samples() -> None:
    large = aggregate_metric(list(range(1, 21)))
    assert large["n"] == 20
    assert large["p95"] == 19.0


def test_summarize_and_render_report_counts_only_completed() -> None:
    rows = [
        {
            "workload": "PERF-01",
            "status": "COMPLETED",
            "ack_ms": 600,
            "first_status_ms": 1200,
            "first_delta_ms": 4000,
            "total_ms": 6000,
            "input_tokens": 7000,
            "output_tokens": 100,
        },
        {
            "workload": "PERF-01",
            "status": "FAILED",
            "ack_ms": 150,
            "total_ms": 300,
        },
    ]
    summary = summarize_rows(
        rows,
        model="gemini-3.1-flash-lite",
        token_limit=20000,
        repeats=2,
        pace_seconds=15.0,
    )
    assert summary["total_runs"] == 2
    assert summary["completed_runs"] == 1
    assert summary["overall_total_ms"]["median"] == 6000.0
    md = render_markdown_report(summary)
    assert "n<10" in md
    assert "gemini-3.1-flash-lite" in md


def test_cli_parser_accepts_expected_flags() -> None:
    args = build_parser().parse_args(
        [
            "--repeats",
            "5",
            "--pace-seconds",
            "10",
            "--workloads",
            "PERF-01,PERF-03",
            "--output-dir",
            "out",
        ]
    )
    assert args.repeats == 5
    assert args.pace_seconds == 10.0
    assert args.workloads == "PERF-01,PERF-03"
