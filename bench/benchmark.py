"""The v0.1 benchmark: latency under load, and behaviour under overload.

    uv run python bench/benchmark.py

Starts the token-gated mock site and a real daemon (pool 10, queue 20) as separate processes
and drives them over HTTP, then checks the PRD's targets:

  headline   20 concurrent callers: p50 < 1s, p99 < 3s, success rate >= 99%
  overload   100 concurrent callers: the excess is turned away with 429 (fast), accepted runs
             keep bounded latency, nothing hangs, and the daemon is healthy afterwards

Run it on a quiet machine. The results record the load average, and say so when the machine
was not quiet, because a busy machine makes every number meaningless.
"""

from __future__ import annotations

import argparse
import asyncio
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from harness import (
    add_browser_argument,
    add_quiet_arguments,
    closed_loop,
    dump,
    ensure_quiet,
    stack,
    summarise,
    system_info,
)

HEADLINE_CONCURRENCY = 20
OVERLOAD_CONCURRENCY = 100
ACCEPTED_BOUND_SECONDS = 10.0  # "bounded": accepted runs under overload stay within this
REJECT_BOUND_SECONDS = 1.0  # a turned-away caller must hear back almost at once


def judge(headline: dict, overload: dict, healthy_after: bool) -> list[dict]:
    h, o = headline, overload
    ms = lambda v: float("inf") if v is None else v  # noqa: E731
    checks = [
        ("headline p50 < 1000 ms", ms(h["accepted_latency_ms"]["p50"]) < 1000,
         f"p50 = {h['accepted_latency_ms']['p50']} ms"),
        ("headline p99 < 3000 ms", ms(h["accepted_latency_ms"]["p99"]) < 3000,
         f"p99 = {h['accepted_latency_ms']['p99']} ms"),
        ("headline success rate >= 99%", (h["success_rate"] or 0) >= 0.99,
         f"{(h['success_rate'] or 0) * 100:.2f}%"),
        ("overload: excess turned away with 429 queue_full",
         o["by_error_code"].get("queue_full", 0) > 0,
         f"{o['by_error_code'].get('queue_full', 0)} of {o['requests']} requests"),
        ("overload: only 200 and queue_full answers",
         set(o["by_status"]) <= {"200", "429"} and set(o["by_error_code"]) <= {"queue_full"},
         f"statuses {o['by_status']}"),
        ("overload: turned-away callers hear back fast",
         ms(o["rejected_latency_ms"]["p99"]) < REJECT_BOUND_SECONDS * 1000,
         f"rejection p99 = {o['rejected_latency_ms']['p99']} ms"),
        (f"overload: accepted p99 < {ACCEPTED_BOUND_SECONDS:g} s (bounded)",
         ms(o["accepted_latency_ms"]["p99"]) < ACCEPTED_BOUND_SECONDS * 1000,
         f"accepted p99 = {o['accepted_latency_ms']['p99']} ms"),
        ("overload: nothing hangs (every request answered)", o["no_answer"] == 0,
         f"{o['no_answer']} unanswered; slowest {o['slowest_any_ms']} ms"),
        ("daemon healthy and serving after overload", healthy_after, ""),
    ]
    return [{"check": name, "passed": bool(ok), "detail": detail} for name, ok, detail in checks]


async def run(args: argparse.Namespace) -> dict:
    info = system_info(args.browser)
    if not info["machine_quiet"]:
        print(
            f"WARNING: the machine is {info['cpu_busy_percent_before']}% busy before the run "
            f"(load {info['load_average_1m']} on {info['cpu_cores']} cores). Numbers from a "
            "busy machine are not meaningful; close other apps, or use --wait-for-quiet.\n"
        )
    browser = info.get("browser_version", info.get("browser"))
    print(f"{info['platform']}, {browser}, commit {info['git_commit']}")

    async with stack(
        none_size=10, queue_depth=20, warm_leases=args.warm_leases, browser=args.browser
    ) as daemon:
        limits = httpx.Limits(max_connections=OVERLOAD_CONCURRENCY + 20)
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0), limits=limits) as client:
            url = f"{daemon.daemon_url}/v1/run/mock.items?q=Item"
            auth = daemon.auth
            await closed_loop(client, url, auth, concurrency=1, total=10)  # warm-up

            print(f"headline: {args.runs} runs, {HEADLINE_CONCURRENCY} concurrent ...")
            started = time.perf_counter()
            samples = await closed_loop(
                client, url, auth, concurrency=HEADLINE_CONCURRENCY, total=args.runs
            )
            headline = summarise(samples, time.perf_counter() - started)
            headline_stats = await daemon.stats(client)

            print(f"overload: {args.overload_runs} requests, {OVERLOAD_CONCURRENCY} concurrent ...")
            started = time.perf_counter()
            samples = await closed_loop(
                client, url, auth, concurrency=OVERLOAD_CONCURRENCY, total=args.overload_runs
            )
            overload = summarise(samples, time.perf_counter() - started)

            after = await client.get(url, headers=auth)
            healthz = await client.get(f"{daemon.daemon_url}/healthz")
            healthy_after = after.status_code == 200 and healthz.status_code == 200
            final_stats = await daemon.stats(client)

    info["load_average_1m_after"] = round(__import__("os").getloadavg()[0], 2)
    return {
        "when": datetime.now(UTC).isoformat(timespec="seconds"),
        "system": info,
        "config": {
            "pool_size": 10,
            "queue_depth": 20,
            "warm_leases": args.warm_leases,
            "rate_limit": "disabled for 127.0.0.1",
        },
        "headline": {"concurrency": HEADLINE_CONCURRENCY, **headline},
        "overload": {"concurrency": OVERLOAD_CONCURRENCY, **overload},
        "daemon_stats_after_headline": headline_stats,
        "daemon_stats_final": final_stats,
        "checks": judge(headline, overload, healthy_after),
    }


def report(results: dict) -> None:
    h, o = results["headline"], results["overload"]
    print("\n## Headline: 20 concurrent callers")
    print(f"- {h['requests']} runs in {h['wall_seconds']}s = {h['throughput_per_second']} runs/s")
    print(f"- latency p50 {h['accepted_latency_ms']['p50']} ms, p95 "
          f"{h['accepted_latency_ms']['p95']} ms, p99 {h['accepted_latency_ms']['p99']} ms, "
          f"max {h['accepted_latency_ms']['max']} ms")
    print(f"- success rate {h['success_rate'] * 100:.2f}%  statuses {h['by_status']}")
    print("\n## Overload: 100 concurrent callers against pool 10 + queue 20")
    print(f"- {o['requests']} requests: statuses {o['by_status']}, codes {o['by_error_code']}")
    print(f"- accepted p50 {o['accepted_latency_ms']['p50']} ms, p99 "
          f"{o['accepted_latency_ms']['p99']} ms; turned-away p99 "
          f"{o['rejected_latency_ms']['p99']} ms; slowest anything {o['slowest_any_ms']} ms")
    print("\n## Targets")
    for check in results["checks"]:
        print(f"- {'PASS' if check['passed'] else 'FAIL'}  {check['check']}  {check['detail']}")
    quiet = results["system"]["machine_quiet"]
    print(f"\nmachine quiet before the run: {quiet} "
          f"({results['system']['cpu_busy_percent_before']}% CPU busy; load "
          f"{results['system']['load_average_1m']} before, "
          f"{results['system']['load_average_1m_after']} after, "
          f"{results['system']['cpu_cores']} cores)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=400, help="headline runs (default 400)")
    parser.add_argument("--overload-runs", type=int, default=600, help="overload requests")
    parser.add_argument("--warm-leases", type=int, default=4, help="ready leases (0 = off)")
    add_browser_argument(parser)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "results")
    add_quiet_arguments(parser)
    args = parser.parse_args()
    if not ensure_quiet(args):
        return 3

    results = asyncio.run(run(args))
    report(results)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = args.out / f"benchmark-{stamp}.json"
    dump(path, results)
    print(f"\nfull results: {path}")
    return 0 if all(c["passed"] for c in results["checks"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
