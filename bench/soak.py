"""The soak test: does memory stay bounded when the daemon runs for a while?

    uv run python bench/soak.py --seconds 180
    uv run python bench/soak.py --seconds 180 --no-recycle     # for comparison

Starts a real daemon, keeps a steady load on it, and samples the daemon's own memory plus that
of everything it started (Chrome and its helpers) every few seconds from /v1/stats. With
recycling on, Chrome is replaced every 150 runs, so memory should stay flat however long it
runs. The verdict compares the first and last third of the run after a warm-up period.

Run it on a quiet machine; the results record the load average.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from harness import (
    Sample,
    add_browser_argument,
    add_quiet_arguments,
    dump,
    ensure_quiet,
    stack,
    summarise,
    system_info,
)

WARMUP_SECONDS = 30
SAMPLE_EVERY = 5.0
GROWTH_LIMIT = 1.25  # last third may be at most 25% above the first third
RECYCLE_AFTER_RUNS = 150
SPARK = "▁▂▃▄▅▆▇█"


def sparkline(values: list[float]) -> str:
    low, high = min(values), max(values)
    span = (high - low) or 1.0
    return "".join(SPARK[min(7, int((v - low) / span * 7.999))] for v in values)


def slope_mb_per_minute(points: list[tuple[float, float]]) -> float:
    """Least-squares slope of memory over time."""
    xs = [t for t, _ in points]
    ys = [m for _, m in points]
    mean_x, mean_y = statistics.fmean(xs), statistics.fmean(ys)
    denominator = sum((x - mean_x) ** 2 for x in xs)
    if denominator == 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / denominator * 60


async def drive(client: httpx.AsyncClient, url: str, headers: dict, until: float, n: int):
    samples: list[Sample] = []

    async def worker() -> None:
        while time.monotonic() < until:
            started = time.perf_counter()
            try:
                response = await client.get(url, headers=headers)
                samples.append(Sample(time.perf_counter() - started, response.status_code))
            except httpx.HTTPError as exc:
                samples.append(Sample(time.perf_counter() - started, None, type(exc).__name__))

    await asyncio.gather(*(worker() for _ in range(n)))
    return samples


async def run(args: argparse.Namespace) -> dict:
    info = system_info(args.browser)
    if not info["machine_quiet"]:
        print(f"WARNING: the machine is {info['cpu_busy_percent_before']}% busy; memory numbers "
              "are less trustworthy on a busy machine. Use --wait-for-quiet.\n")
    recycle = 10_000_000 if args.no_recycle else RECYCLE_AFTER_RUNS
    print(f"{args.seconds}s soak, {args.concurrency} concurrent, "
          f"{'NO recycling' if args.no_recycle else f'recycle every {recycle} runs'}")

    timeline: list[dict] = []
    async with stack(
        none_size=10, queue_depth=20, recycle_after_runs=recycle, warm_leases=args.warm_leases,
        browser=args.browser,
    ) as daemon:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0)) as client:
            url = f"{daemon.daemon_url}/v1/run/mock.items?q=Item"
            start = time.monotonic()
            loader = asyncio.create_task(
                drive(client, url, daemon.auth, start + args.seconds, args.concurrency)
            )
            while not loader.done():
                await asyncio.sleep(SAMPLE_EVERY)
                stats = await daemon.stats(client)
                proc = stats["process"]
                timeline.append(
                    {
                        "t": round(time.monotonic() - start, 1),
                        "daemon_mb": proc["daemon_rss_mb"],
                        "children_mb": proc["children_rss_mb"],
                        "total_mb": round(proc["daemon_rss_mb"] + proc["children_rss_mb"], 1),
                        "runs": stats["runs"]["total"],
                        "chrome_restarts": stats["lanes"]["none"]["chrome_restarts"],
                    }
                )
            samples = await loader
            final = await daemon.stats(client)

    steady = [p for p in timeline if p["t"] >= WARMUP_SECONDS]
    third = max(1, len(steady) // 3)
    first = statistics.fmean(p["total_mb"] for p in steady[:third])
    last = statistics.fmean(p["total_mb"] for p in steady[-third:])
    growth = last / first if first else float("inf")
    slope = slope_mb_per_minute([(p["t"], p["total_mb"]) for p in steady])
    wall = args.seconds
    summary = summarise(samples, wall)
    restarts = final["lanes"]["none"]["chrome_restarts"]

    checks = [
        {"check": f"memory flat: last third <= {GROWTH_LIMIT:.2f}x first third",
         "passed": growth <= GROWTH_LIMIT,
         "detail": f"{first:.0f} MB -> {last:.0f} MB ({growth:.2f}x)"},
        {"check": "success rate >= 99%", "passed": (summary["success_rate"] or 0) >= 0.99,
         "detail": f"{(summary['success_rate'] or 0) * 100:.2f}% of {summary['requests']} runs"},
    ]
    if not args.no_recycle:
        checks.append({"check": "Chrome was recycled during the soak", "passed": restarts >= 1,
                       "detail": f"{restarts} restarts"})
    return {
        "when": datetime.now(UTC).isoformat(timespec="seconds"),
        "system": info,
        "config": {"seconds": args.seconds, "concurrency": args.concurrency,
                   "warm_leases": args.warm_leases,
                   "recycle_after_runs": None if args.no_recycle else recycle},
        "load": summary,
        "memory": {"first_third_mb": round(first, 1), "last_third_mb": round(last, 1),
                   "growth_ratio": round(growth, 3), "slope_mb_per_minute": round(slope, 2),
                   "max_total_mb": max(p["total_mb"] for p in timeline)},
        "chrome_restarts": restarts,
        "timeline": timeline,
        "checks": checks,
    }


def report(results: dict) -> None:
    totals = [p["total_mb"] for p in results["timeline"]]
    mem, load = results["memory"], results["load"]
    print(f"\nmemory (daemon + Chrome), one sample every {SAMPLE_EVERY:g}s:")
    print(f"  {sparkline(totals)}")
    print(f"  min {min(totals):.0f} MB   max {max(totals):.0f} MB   "
          f"slope {mem['slope_mb_per_minute']:+.1f} MB/min")
    latency = load["accepted_latency_ms"]
    print(f"\n{load['requests']} runs, {load['throughput_per_second']} runs/s, "
          f"p50 {latency['p50']} ms, p99 {latency['p99']} ms, max {latency['max']} ms, "
          f"Chrome restarts {results['chrome_restarts']}")
    print("\n## Checks")
    for c in results["checks"]:
        print(f"- {'PASS' if c['passed'] else 'FAIL'}  {c['check']}  {c['detail']}")
    print(f"\nmachine quiet before the run: {results['system']['machine_quiet']} "
          f"({results['system']['cpu_busy_percent_before']}% CPU busy, "
          f"{results['system']['cpu_cores']} cores)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--warm-leases", type=int, default=4, help="ready leases (0 = off)")
    parser.add_argument("--no-recycle", action="store_true", help="turn Chrome recycling off")
    add_browser_argument(parser)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "results")
    add_quiet_arguments(parser)
    args = parser.parse_args()
    if not ensure_quiet(args):
        return 3
    results = asyncio.run(run(args))
    report(results)
    tag = "soak-norecycle" if args.no_recycle else "soak"
    path = args.out / f"{tag}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    dump(path, results)
    print(f"\nfull results: {path}")
    return 0 if all(c["passed"] for c in results["checks"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
