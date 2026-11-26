"""Prometheus / OpenTelemetry text exposition for operational SLO metrics."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

# Standard latency buckets (in seconds) covering warm hits (<100ms) through cold/slow runs (60s).
LATENCY_BUCKETS_SECONDS: tuple[float, ...] = (
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
    30.0,
    60.0,
)


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render_prometheus(snapshot: Mapping[str, Any]) -> str:
    """Format a pool metrics snapshot in Prometheus 0.0.4 text exposition format."""
    lines: list[str] = []
    lanes: Mapping[str, Mapping[str, Any]] = snapshot.get("lanes", {})

    lines.append("# HELP browser_pool_queue_depth Current number of runs queued per browser lane.")
    lines.append("# TYPE browser_pool_queue_depth gauge")
    for label in sorted(lanes):
        queued = lanes[label].get("queued", 0)
        lines.append(f'browser_pool_queue_depth{{lane="{_escape_label(label)}"}} {queued}')

    lines.append(
        "# HELP browser_crash_restarts_total Total browser restarts per lane "
        "(crashes or recycling)."
    )
    lines.append("# TYPE browser_crash_restarts_total counter")
    for label in sorted(lanes):
        restarts = lanes[label].get("chrome_restarts", 0)
        lines.append(
            f'browser_crash_restarts_total{{lane="{_escape_label(label)}"}} {restarts}'
        )

    runs: Mapping[str, Any] = snapshot.get("runs", {})
    total_runs = int(runs.get("total", 0))
    by_outcome: Mapping[str, int] = runs.get("by_outcome", {})
    ok_runs = int(by_outcome.get("ok", 0))
    success_rate = (ok_runs / total_runs) if total_runs > 0 else 1.0

    lines.append("# HELP recipe_success_rate Ratio of successful recipe runs (0.0 to 1.0).")
    lines.append("# TYPE recipe_success_rate gauge")
    lines.append(f"recipe_success_rate {success_rate:.6f}")

    if by_outcome:
        lines.append("# HELP api_everything_runs_total Total recipe runs by outcome.")
        lines.append("# TYPE api_everything_runs_total counter")
        for outcome in sorted(by_outcome):
            lines.append(
                f'api_everything_runs_total{{outcome="{_escape_label(outcome)}"}} '
                f"{by_outcome[outcome]}"
            )

    hist: Mapping[str, Any] = snapshot.get("latency_histogram", {})
    bounds: tuple[float, ...] = tuple(hist.get("bounds", LATENCY_BUCKETS_SECONDS))
    counts: list[int] = list(hist.get("buckets", [0] * (len(bounds) + 1)))
    latency_sum = float(hist.get("sum_seconds", 0.0))
    latency_count = int(hist.get("count", 0))

    lines.append(
        "# HELP browser_lease_latency_seconds Histogram of recipe run latency on browser leases."
    )
    lines.append("# TYPE browser_lease_latency_seconds histogram")
    for bound, count in zip(bounds, counts, strict=False):
        lines.append(f'browser_lease_latency_seconds_bucket{{le="{bound}"}} {count}')
    inf_count = counts[-1] if counts else latency_count
    lines.append(f'browser_lease_latency_seconds_bucket{{le="+Inf"}} {inf_count}')
    lines.append(f"browser_lease_latency_seconds_sum {latency_sum:.6f}")
    lines.append(f"browser_lease_latency_seconds_count {latency_count}")

    return "\n".join(lines) + "\n"
