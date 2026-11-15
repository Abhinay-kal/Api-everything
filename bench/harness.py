"""Shared pieces for the benchmark scripts.

Everything is started the way a user would run it: the mock site and the daemon are separate
processes, and load comes from this process over real HTTP. That keeps the numbers honest:
the daemon is not sharing an event loop (or a GIL) with the thing measuring it.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import platform
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import psutil

REPO = Path(__file__).resolve().parents[1]
BUNDLED_MOCK_RECIPE = REPO / "src" / "api_everything" / "recipes" / "mock" / "items.yaml"
CHROME_PATHS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def chrome_version() -> str:
    for path in CHROME_PATHS:
        if Path(path).exists():
            out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=20)
            return out.stdout.strip() or "unknown"
    return "unknown"


def _headless_shell_revision() -> str | None:
    """The headless-shell build this Playwright launches (older ones may sit in the cache)."""
    import json

    import playwright

    listing = Path(playwright.__file__).parent / "driver" / "package" / "browsers.json"
    for entry in json.loads(listing.read_text())["browsers"]:
        if entry["name"] == "chromium-headless-shell":
            return entry["revision"]
    return None


def chromium_version() -> str:
    """Version of Playwright's managed Chromium: the headless shell the daemon launches."""
    revision = _headless_shell_revision()
    custom = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    roots = [Path(custom)] if custom else [
        Path.home() / "Library" / "Caches" / "ms-playwright",
        Path.home() / ".cache" / "ms-playwright",
    ]
    for root in roots:
        for exe in root.glob(f"chromium_headless_shell-{revision}/*/chrome-headless-shell"):
            out = subprocess.run([str(exe), "--version"], capture_output=True, text=True,
                                 timeout=20)
            return out.stdout.strip() or "unknown"
    return "unknown"


def browser_version(browser: str) -> str:
    return chromium_version() if browser == "chromium" else chrome_version()


def add_browser_argument(parser) -> None:
    parser.add_argument(
        "--browser",
        choices=["chrome", "chromium"],
        default="chrome",
        help="which browser the daemon uses for the shared lane (default chrome)",
    )


def git_commit() -> str:
    out = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True
    )
    return out.stdout.strip() or "unknown"


QUIET_MAX_BUSY_PERCENT = 25.0  # the machine counts as quiet at or below this much CPU use
QUIET_SUSTAIN_SECONDS = 60.0  # ...and must stay that quiet for this long


def cpu_busy_percent(seconds: float = 5.0) -> float:
    """How busy the whole machine is right now, averaged over a short window (0 to 100)."""
    return psutil.cpu_percent(interval=seconds)


def wait_for_quiet(
    *,
    max_busy_percent: float = QUIET_MAX_BUSY_PERCENT,
    sustain_seconds: float = QUIET_SUSTAIN_SECONDS,
    timeout_seconds: float = 600.0,
    sample=lambda: cpu_busy_percent(2.0),
    clock=time.monotonic,
    say=print,
) -> bool:
    """Block until the machine has been quiet for `sustain_seconds`, or give up.

    `sample` takes a measurement and itself takes a moment (it averages over an interval), so
    the loop needs no extra sleep. Returns True when a quiet window was found, False on timeout.
    """
    started = clock()
    quiet_since: float | None = None
    last_report = started - 30
    while True:
        now = clock()
        busy = sample()
        if busy <= max_busy_percent:
            quiet_since = now if quiet_since is None else quiet_since
            if now - quiet_since >= sustain_seconds:
                return True
        else:
            quiet_since = None
        if now - started >= timeout_seconds:
            return False
        if now - last_report >= 30:
            last_report = now
            say(f"waiting for a quiet machine: {busy:.0f}% busy (need <= {max_busy_percent:.0f}% "
                f"for {sustain_seconds:.0f}s), {timeout_seconds - (now - started):.0f}s left")


def add_quiet_arguments(parser) -> None:
    parser.add_argument(
        "--wait-for-quiet",
        action="store_true",
        help="wait until the machine is quiet before running (otherwise it only warns)",
    )
    parser.add_argument(
        "--wait-timeout-minutes",
        type=float,
        default=10.0,
        help="with --wait-for-quiet, give up after this long (default 10)",
    )
    parser.add_argument(
        "--run-anyway",
        action="store_true",
        help="with --wait-for-quiet, run even if no quiet window appeared (results are marked)",
    )


def ensure_quiet(args) -> bool:
    """Wait for quiet if asked. False means: do not run (no quiet window, no --run-anyway)."""
    if not args.wait_for_quiet:
        return True
    print(f"waiting up to {args.wait_timeout_minutes:g} minutes for a quiet machine ...")
    if wait_for_quiet(timeout_seconds=args.wait_timeout_minutes * 60):
        print("the machine is quiet; starting.")
        return True
    if args.run_anyway:
        print("no quiet window appeared; running anyway (results will be marked not quiet).")
        return True
    print("no quiet window appeared; not running, because the numbers would not be valid. "
          "Close heavy apps (virtual machines, Docker, editors) or use --run-anyway.")
    return False


def system_info(browser: str = "chrome") -> dict:
    load1, load5, load15 = os.getloadavg()
    cores = os.cpu_count() or 1
    busy = cpu_busy_percent(5.0)  # measured now, not the lagging load average
    return {
        "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": platform.python_version(),
        "cpu_cores": cores,
        "browser": browser,
        "browser_version": browser_version(browser),
        "git_commit": git_commit(),
        "cpu_busy_percent_before": round(busy, 1),
        "load_average_1m": round(load1, 2),
        "load_per_core": round(load1 / cores, 2),
        # A busy machine makes every number meaningless, so say so right in the results.
        "machine_quiet": busy <= QUIET_MAX_BUSY_PERCENT,
    }


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


@dataclass
class Sample:
    seconds: float
    status: int | None  # None: no HTTP answer at all (timeout, connection error)
    code: str | None = None  # the error code from the envelope, for non-200 answers


@dataclass
class Stack:
    daemon_url: str
    mock_url: str
    token: str
    auth: dict = field(default_factory=dict)

    async def stats(self, client: httpx.AsyncClient) -> dict:
        response = await client.get(f"{self.daemon_url}/v1/stats", headers=self.auth)
        return response.json()


def _write_config(tmp: Path, daemon_port: int, mock_port: int, settings: dict) -> Path:
    recipes = tmp / "recipes" / "mock"
    recipes.mkdir(parents=True)
    # The same demo recipe, pointed at this run's mock-site port.
    text = BUNDLED_MOCK_RECIPE.read_text().replace("127.0.0.1:8799", f"127.0.0.1:{mock_port}")
    (recipes / "items.yaml").write_text(text)
    config = tmp / "config.yaml"
    config.write_text(
        "\n".join(
            [
                "server:",
                f"  port: {daemon_port}",
                "pool:",
                f"  none_size: {settings['none_size']}",
                f"  queue_depth: {settings['queue_depth']}",
                f"  warm_leases: {settings['warm_leases']}",
                f"  recycle_after_runs: {settings['recycle_after_runs']}",
                "deadline:",
                f"  default_seconds: {settings['deadline_seconds']}",
                "  max_seconds: 120",
                # The politeness limiter is for real sites. Here it is set so high it never
                # waits, so the numbers measure the pool and not the limiter.
                "rate_limits:",
                '  "127.0.0.1":',
                "    rate_per_second: 100000",
                "    burst: 100000",
                "    max_wait_seconds: 0",
                f"recipes_dir: {tmp / 'recipes'}",
                "",
            ]
        )
    )
    return config


async def _wait_healthy(url: str, process: subprocess.Popen, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    async with httpx.AsyncClient() as client:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"{url} exited early with code {process.returncode}")
            with contextlib.suppress(httpx.HTTPError):
                if (await client.get(f"{url}/healthz", timeout=2)).status_code == 200:
                    return
            await asyncio.sleep(0.5)
    raise RuntimeError(f"{url} did not become healthy within {timeout:g}s")


@contextlib.asynccontextmanager
async def stack(
    *,
    none_size: int = 10,
    queue_depth: int = 20,
    recycle_after_runs: int = 200,
    deadline_seconds: int = 30,
    warm_leases: int = 4,
    browser: str = "chrome",
) -> AsyncIterator[Stack]:
    """Start the mock site and a real daemon as processes; stop and clean up afterwards."""
    tmp = Path(tempfile.mkdtemp(prefix="api-everything-bench-"))
    mock_port, daemon_port = free_port(), free_port()
    token = secrets.token_urlsafe(16)
    settings = {
        "none_size": none_size,
        "queue_depth": queue_depth,
        "recycle_after_runs": recycle_after_runs,
        "deadline_seconds": deadline_seconds,
        "warm_leases": warm_leases,
    }
    config = _write_config(tmp, daemon_port, mock_port, settings)
    env = dict(
        os.environ,
        API_EVERYTHING_TOKEN=token,
        MOCK_SITE_PORT=str(mock_port),
        API_EVERYTHING__BROWSER=browser,
    )
    # The daemon's own stdout holds one metadata-only line per run; keep it for inspection.
    log = (tmp / "daemon.log").open("w")
    mock = subprocess.Popen(
        [sys.executable, "-m", "api_everything.mock_site"], env=env, stdout=log, stderr=log
    )
    daemon = subprocess.Popen(
        [sys.executable, "-m", "api_everything", "serve", "--config", str(config)],
        env=env,
        stdout=log,
        stderr=log,
    )
    try:
        mock_url = f"http://127.0.0.1:{mock_port}"
        daemon_url = f"http://127.0.0.1:{daemon_port}"
        await _wait_healthy(mock_url, mock, 30)
        await _wait_healthy(daemon_url, daemon, 180)  # Chrome has to start
        yield Stack(daemon_url, mock_url, token, {"Authorization": f"Bearer {token}"})
    finally:
        for process in (daemon, mock):
            process.terminate()
        for process in (daemon, mock):
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
        log.close()
        shutil.rmtree(tmp, ignore_errors=True)


async def closed_loop(
    client: httpx.AsyncClient,
    url: str,
    headers: dict,
    *,
    concurrency: int,
    total: int,
) -> list[Sample]:
    """Keep `concurrency` requests in flight until `total` have completed."""
    samples: list[Sample] = []
    issued = 0

    async def worker() -> None:
        nonlocal issued
        while issued < total:
            issued += 1
            started = time.perf_counter()
            try:
                response = await client.get(url, headers=headers)
                code = None
                if response.status_code != 200:
                    with contextlib.suppress(ValueError, KeyError):
                        code = response.json()["error"]["code"]
                sample = Sample(time.perf_counter() - started, response.status_code, code)
            except httpx.HTTPError as exc:
                sample = Sample(time.perf_counter() - started, None, type(exc).__name__)
            samples.append(sample)

    await asyncio.gather(*(worker() for _ in range(concurrency)))
    return samples


def summarise(samples: list[Sample], wall_seconds: float) -> dict:
    ok = [s.seconds for s in samples if s.status == 200]
    by_status: dict[str, int] = {}
    by_code: dict[str, int] = {}
    for sample in samples:
        by_status[str(sample.status)] = by_status.get(str(sample.status), 0) + 1
        if sample.code:
            by_code[sample.code] = by_code.get(sample.code, 0) + 1
    rejected = [s.seconds for s in samples if s.status == 429]

    def ms(value: float | None) -> float | None:
        return None if value is None else round(value * 1000, 1)

    return {
        "requests": len(samples),
        "wall_seconds": round(wall_seconds, 2),
        "throughput_per_second": round(len(ok) / wall_seconds, 1) if wall_seconds else None,
        "success_rate": round(len(ok) / len(samples), 4) if samples else None,
        "by_status": by_status,
        "by_error_code": by_code,
        "accepted_latency_ms": {
            "p50": ms(percentile(ok, 50)),
            "p95": ms(percentile(ok, 95)),
            "p99": ms(percentile(ok, 99)),
            "max": ms(max(ok)) if ok else None,
        },
        "rejected_latency_ms": {
            "p50": ms(percentile(rejected, 50)),
            "p99": ms(percentile(rejected, 99)),
            "max": ms(max(rejected)) if rejected else None,
        },
        "slowest_any_ms": ms(max((s.seconds for s in samples), default=None)),
        "no_answer": sum(1 for s in samples if s.status is None),
    }


def dump(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n")
