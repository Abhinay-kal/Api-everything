"""The pool: bounded concurrency, a bounded queue, and Chrome that stays healthy.

A run has to pass four gates before it touches a page, and the pool owns all of them:

1. a **lane** slot. `session: none` runs share one lane; each `profile:<name>` has its own.
   A lane runs at most N at a time and queues at most M more; past that a run is turned away
   at once with 429 `queue_full` (backpressure) instead of piling up without limit;
2. the per-domain **rate limiter** (wait a little, or 429 `rate_limited`);
3. a **browser lease**: the lane's warm Chrome, replaced when it is due or has died;
4. the **engine**, given whatever is left of the run's single deadline.

One deadline covers all four, starting when the run arrives. What the run was doing when it
ran out decides the error: still waiting gives 429, executing gives 504.

Chrome is recycled after a configured number of runs or minutes (new runs move to a fresh
Chrome while the old one finishes its in-flight runs), and a Chrome that dies is replaced,
with a capped restart backoff so a broken install cannot spin the CPU.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import time
from collections import Counter, deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from api_everything.config import Config
from api_everything.driver import (
    BrowserDriver,
    BrowserNotInstalled,
    BrowserNotRunning,
    ChromeAttachDriver,
    ChromeProfileDriver,
    Lease,
    shared_driver_class,
)
from api_everything.engine import ItemSink, RunResult, precheck, run_recipe
from api_everything.errors import RunError
from api_everything.hooks import Hook
from api_everything.metrics import LATENCY_BUCKETS_SECONDS
from api_everything.ratelimit import RateLimiter
from api_everything.recipe import Recipe

# A Chrome that keeps failing to start is retried after 1s, 2s, 4s ... up to this many seconds.
MAX_RESTART_BACKOFF = 30.0
# Latency percentiles are computed over the most recent runs, not since startup.
LATENCY_WINDOW = 1000

Runner = Callable[..., Awaitable[RunResult]]


class _Browser:
    """One running Chrome plus the counters that decide when to recycle it."""

    def __init__(self, driver: BrowserDriver, now: float, warm_target: int = 0) -> None:
        self.driver = driver
        self.started_at = now
        self.runs = 0
        self.active = 0
        self.retiring = False
        self.stopped = False
        self.idle = asyncio.Event()
        self.idle.set()
        # Leases opened ahead of time. Opening one costs far more than navigating a page.
        self.warm: list[Lease] = []
        self._warm_target = warm_target
        self._refiller: asyncio.Task[None] | None = None

    def refill(self) -> None:
        """Top up the ready leases in the background, one at a time, but only while idle.

        Opening a page interferes with pages that are navigating (measured: navigation got
        many times slower while pages were being created), so opening leases while runs are
        in flight makes a busy pool slower, not faster. Ready leases are therefore opened only
        in quiet moments, for the next burst to use.
        """
        if self._warm_target and not self.retiring and not self.stopped and self.active == 0:
            if self._refiller is None or self._refiller.done():
                self._refiller = asyncio.ensure_future(self._fill())

    async def _fill(self) -> None:
        while (
            len(self.warm) < self._warm_target
            and not self.retiring
            and not self.stopped
            and self.active == 0
        ):
            try:
                lease = await self.driver.open_lease()
            except Exception:
                return  # runs open one on demand; the next take() tries the refill again
            if self.retiring or self.stopped:
                await self.driver.close_lease(lease)
                return
            self.warm.append(lease)

    async def take(self) -> Lease:
        """A ready lease if there is one, else open one now."""
        lease = self.warm.pop() if self.warm else None
        return lease if lease is not None else await self.driver.open_lease()

    async def close_warm(self) -> None:
        if self._refiller is not None:
            self._refiller.cancel()
        leases, self.warm = self.warm, []
        for lease in leases:
            await self.driver.close_lease(lease)  # never raises

    def lease(self) -> None:
        self.runs += 1
        self.active += 1
        self.idle.clear()

    def release(self) -> None:
        self.active -= 1
        if self.active == 0:
            self.idle.set()
            self.refill()  # a quiet moment: the right time to open ready leases


class _BrowserHolder:
    """Keeps one healthy Chrome ready for a lane, recycling and replacing it as needed."""

    def __init__(
        self,
        factory: Callable[[], BrowserDriver],
        *,
        recycle_runs: int,
        recycle_seconds: float,
        exclusive: bool,
        warm_leases: int = 0,
        clock: Callable[[], float],
    ) -> None:
        self._warm_leases = warm_leases
        self._factory = factory
        self._recycle_runs = recycle_runs
        self._recycle_seconds = recycle_seconds
        # A profile directory can be opened by only one Chrome at a time, so the old one must
        # be fully stopped before its replacement starts. Other lanes start the new one first.
        self._exclusive = exclusive
        self._clock = clock
        self._lock = asyncio.Lock()
        self._current: _Browser | None = None
        self._failures = 0
        self._retry_at = 0.0
        self._background: set[asyncio.Task[None]] = set()
        self.restarts = 0

    async def warm(self) -> None:
        """Start the browser ahead of the first run, so that run does not pay for it."""
        async with self._lock:
            if self._current is None:
                await self._replace(None)

    async def lease(self) -> _Browser:
        async with self._lock:
            browser = self._current
            if browser is None or not browser.driver.is_alive() or self._due(browser):
                browser = await self._replace(browser)
            browser.lease()
            return browser

    def release(self, browser: _Browser) -> None:
        browser.release()
        if browser.retiring and browser.active == 0:
            self._spawn(self._stop(browser))

    async def stop(self) -> None:
        current, self._current = self._current, None
        if current is not None:
            await self._stop(current)
        if self._background:
            await asyncio.gather(*self._background, return_exceptions=True)

    @property
    def warm_count(self) -> int:
        return len(self._current.warm) if self._current is not None else 0

    def _due(self, browser: _Browser) -> bool:
        too_many = browser.runs >= self._recycle_runs
        too_old = self._clock() - browser.started_at >= self._recycle_seconds
        return too_many or too_old

    async def _replace(self, old: _Browser | None) -> _Browser:
        now = self._clock()
        if now < self._retry_at:
            raise self._unavailable(
                "the browser failed to start recently; backing off", self._retry_at - now
            )
        if old is not None:
            old.retiring = True
            if self._exclusive:
                await old.idle.wait()  # let in-flight runs finish, then free the profile
                await self._stop(old)
        new = _Browser(self._factory(), now, self._warm_leases)
        try:
            await new.driver.start()
        except BrowserNotInstalled as exc:
            # Retrying cannot install a browser, so there is no backoff: every run says so.
            if self._exclusive:
                self._current = None
            raise RunError("browser_not_installed", str(exc), http_status=503) from exc
        except Exception as exc:
            self._failures += 1
            backoff = min(2.0 ** (self._failures - 1), MAX_RESTART_BACKOFF)
            self._retry_at = now + backoff
            if self._exclusive:
                self._current = None
            # A Chrome the user must start says exactly how; other failures give only the type.
            what = (
                str(exc)
                if isinstance(exc, BrowserNotRunning)
                else f"the browser could not be started ({type(exc).__name__})"
            )
            raise self._unavailable(what, backoff) from exc
        self._failures = 0
        self._retry_at = 0.0
        self._current = new
        new.refill()  # start opening ready leases right away
        if old is not None:
            self.restarts += 1
            if not self._exclusive and old.active == 0:
                self._spawn(self._stop(old))
        return new

    @staticmethod
    def _unavailable(message: str, retry_in: float) -> RunError:
        retry_after = max(1, math.ceil(retry_in))
        return RunError(
            "browser_unavailable",
            f"{message}; try again in about {retry_after}s",
            http_status=503,
            meta={"retry_after": retry_after},
        )

    async def _stop(self, browser: _Browser) -> None:
        if browser.stopped:
            return
        browser.stopped = True
        await browser.close_warm()
        with contextlib.suppress(Exception):  # a dead Chrome may refuse to close cleanly
            await browser.driver.stop()

    def _spawn(self, coro: Awaitable[None]) -> None:
        task = asyncio.ensure_future(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)


class _Lane:
    """A concurrency limit and a bounded waiting line in front of one kind of browser."""

    def __init__(
        self, label: str, holder: _BrowserHolder, *, concurrency: int, queue_depth: int
    ) -> None:
        self.label = label
        self.holder = holder
        self.concurrency = concurrency
        self.queue_depth = queue_depth
        self.running = 0
        self.waiting = 0
        self._slots = asyncio.Semaphore(concurrency)

    async def enter(self) -> None:
        # No await between this check and the increment, so concurrent arrivals cannot
        # both squeeze into the last queue place.
        if self._slots.locked() and self.waiting >= self.queue_depth:
            raise RunError(
                "queue_full",
                f"{self.label} is at capacity ({self.concurrency} running, "
                f"{self.queue_depth} waiting); try again shortly",
                http_status=429,
                meta={"retry_after": 1, "lane": self.label},
            )
        self.waiting += 1
        try:
            await self._slots.acquire()
        finally:
            self.waiting -= 1
        self.running += 1

    def leave(self) -> None:
        self.running -= 1
        self._slots.release()


@dataclass
class _RunInfo:
    executed: bool = False


class Pool:
    def __init__(
        self,
        config: Config,
        *,
        driver_factory: Callable[[], BrowserDriver] | None = None,
        profile_driver_factory: Callable[[Path], BrowserDriver] | None = None,
        attach_driver_factory: Callable[[str, str], BrowserDriver] | None = None,
        runner: Runner = run_recipe,
        limiter: RateLimiter | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._driver_factory = driver_factory or shared_driver_class(config.browser)
        self._profile_factory = profile_driver_factory or ChromeProfileDriver
        self._attach_factory = attach_driver_factory or ChromeAttachDriver
        self._runner = runner
        self._clock = clock
        self._limiter = limiter or RateLimiter(config.rate_limit_for, clock=clock)
        self._lanes: dict[str, _Lane] = {"none": self._new_lane("none", self._driver_factory)}
        self._outcomes: Counter[str] = Counter()
        self._background: set[asyncio.Task[None]] = set()
        self._latencies: deque[float] = deque(maxlen=LATENCY_WINDOW)
        self._latency_buckets: list[int] = [0] * (len(LATENCY_BUCKETS_SECONDS) + 1)
        self._latency_sum_seconds: float = 0.0
        self._latency_count: int = 0

    def _new_lane(
        self, label: str, factory: Callable[[], BrowserDriver], *, profile: bool = False
    ) -> _Lane:
        pool = self._config.pool
        holder = _BrowserHolder(
            factory,
            recycle_runs=pool.recycle_after_runs,
            recycle_seconds=pool.recycle_after_minutes * 60,
            exclusive=profile,
            warm_leases=0 if profile else pool.warm_leases,
            clock=self._clock,
        )
        concurrency = pool.profile_concurrency if profile else pool.none_size
        return _Lane(label, holder, concurrency=concurrency, queue_depth=pool.queue_depth)

    async def start(self) -> None:
        """Start the shared Chrome now, so the first run is as fast as the rest."""
        await self._lanes["none"].holder.warm()

    async def stop(self) -> None:
        if self._background:
            await asyncio.gather(*self._background, return_exceptions=True)
        for lane in self._lanes.values():
            await lane.holder.stop()

    def _lane_for(self, recipe: Recipe) -> _Lane:
        name = recipe.profile_name
        if name is None:
            return self._lanes["none"]
        label = f"profile:{name}"
        if label not in self._lanes:
            attach = self._config.profile_attach(name)
            directory = self._config.profile_dir(name)
            if attach is not None:  # a Chrome the user started: connect, never launch
                url = attach.url

                def make() -> BrowserDriver:
                    return self._attach_factory(url, name)
            else:

                def make() -> BrowserDriver:
                    return self._profile_factory(directory)

            self._lanes[label] = self._new_lane(label, make, profile=True)
        return self._lanes[label]

    async def run(
        self,
        recipe: Recipe,
        params: Mapping[str, Any] | None = None,
        *,
        deadline_seconds: float | None = None,
        hook: Hook | None = None,
        debug_capture: bool = False,
        on_item: ItemSink | None = None,
    ) -> RunResult:
        """Run a recipe within one end-to-end deadline, covering waiting and execution.

        `on_item` hands a `collect: all` run's items to the caller as they are captured. It
        changes nothing else: same queue, rate limit, deadline, errors and counting.
        """
        limits = self._config.deadline
        wanted = limits.default_seconds if deadline_seconds is None else deadline_seconds
        if recipe.deadline_seconds is not None:
            wanted = min(wanted, recipe.deadline_seconds)
        budget = min(wanted, limits.max_seconds)  # callers may lower the deadline, never raise it
        started = self._clock()
        info = _RunInfo()
        try:
            result = await self._execute(
                recipe,
                params,
                budget,
                started,
                hook,
                info,
                debug_capture=debug_capture,
                on_item=on_item,
            )
        except RunError as err:
            self._record(err.code, started, info)
            raise
        self._record("ok", started, info)
        return result

    async def _execute(
        self,
        recipe: Recipe,
        params: Mapping[str, Any] | None,
        budget: float,
        started: float,
        hook: Hook | None,
        info: _RunInfo,
        *,
        debug_capture: bool = False,
        on_item: ItemSink | None = None,
    ) -> RunResult:
        # Fail fast: bad parameters or a forbidden eval cost no queue place, token or Chrome.
        precheck(recipe, params, self._config.allow_eval)
        lane = self._lane_for(recipe)
        host = urlsplit(recipe.url).hostname or ""

        def left() -> float:
            return budget - (self._clock() - started)

        # Gate 1: a place in the lane. Turned away at once if the waiting line is full.
        try:
            async with asyncio.timeout(max(left(), 0)):
                await lane.enter()
        except TimeoutError:
            raise RunError(
                "queue_timeout",
                f"no free browser within {budget:g}s; try again shortly",
                http_status=429,
                meta={"retry_after": 1, "lane": lane.label},
            ) from None
        try:
            # Gate 2: be polite to the site. The wait may not exceed what is left of the deadline.
            await self._limiter.acquire(host, max_wait=left())
            # Gate 3: a warm browser. Starting one is not interrupted by the deadline (a
            # half-started Chrome would be orphaned); the engine just gets less time.
            browser = await lane.holder.lease()
            try:
                info.executed = True
                return await self._call_runner(
                    browser,
                    recipe,
                    params,
                    max(left(), 0.001),
                    hook,
                    debug_capture=debug_capture,
                    on_item=on_item,
                )
            finally:
                lane.holder.release(browser)
        finally:
            lane.leave()

    @staticmethod
    def _attached_login_required(recipe: Recipe, err: RunError) -> RunError:
        """The engine names `login`; for an attached profile the right command is `chrome`."""
        name = recipe.profile_name
        return RunError(
            "login_required",
            f"the site showed a logged-out page; sign in in the Chrome started by "
            f"`api-everything chrome {name}` (it stays open, no need to stop the daemon)",
            http_status=err.http_status,
            meta=err.meta,
        )

    async def _recycle_or_close(self, browser: _Browser, lease: Lease, clean_ok: bool) -> None:
        pool_cfg = self._config.pool
        uses = getattr(lease, "_ae_uses", 0) + 1
        lease._ae_uses = uses  # type: ignore[attr-defined]
        can_reuse = (
            pool_cfg.reuse_contexts
            and clean_ok
            and not browser.retiring
            and not browser.stopped
            and browser.driver.is_alive()
            and uses < pool_cfg.reuse_max_runs
        )
        if can_reuse:
            try:
                await lease.context.clear_cookies()
                await lease.page.goto("about:blank", wait_until="commit")
                await lease.page.evaluate(
                    "() => { try { localStorage.clear(); sessionStorage.clear(); } catch {} }"
                )
                browser.warm.append(lease)
                return
            except Exception:
                pass
        await browser.driver.close_lease(lease)

    def _runner_options(
        self,
        remaining: float,
        hook: Hook | None,
        lease: Lease,
        debug_capture: bool,
        on_item: ItemSink | None,
    ) -> dict[str, Any]:
        """The engine's keyword arguments; the optional ones are left out unless asked for."""
        options: dict[str, Any] = {
            "limits": self._config.limits,
            "deadline_seconds": remaining,
            "allow_eval": self._config.allow_eval,
            "hook": hook,
            "lease": lease,
        }
        if debug_capture:
            options["debug_capture"] = True
        if on_item is not None:
            options["on_item"] = on_item
        return options

    async def _call_runner(
        self,
        browser: _Browser,
        recipe: Recipe,
        params: Mapping[str, Any] | None,
        remaining: float,
        hook: Hook | None,
        *,
        debug_capture: bool = False,
        on_item: ItemSink | None = None,
    ) -> RunResult:
        lease: Lease | None = None
        clean_ok = False
        try:
            lease = await browser.take()
            options = self._runner_options(remaining, hook, lease, debug_capture, on_item)
            result = await self._runner(browser.driver, recipe, params, **options)
            clean_ok = True
            return result
        except RunError as err:
            if not browser.driver.is_alive():
                raise self._crashed(recipe) from err
            if err.code == "login_required" and recipe.profile_name:
                if self._config.profile_attach(recipe.profile_name) is not None:
                    raise self._attached_login_required(recipe, err) from err
            raise
        except Exception as exc:
            if not browser.driver.is_alive():
                raise self._crashed(recipe) from exc
            raise RunError(
                "internal_error",
                f"unexpected {type(exc).__name__} while running the recipe",
                http_status=500,
                meta={"recipe": recipe.name},
            ) from exc
        finally:
            if lease is not None:
                # Release it in the background: the caller should not wait for a context to close.
                task = asyncio.ensure_future(
                    self._recycle_or_close(browser, lease, clean_ok and recipe.session == "none")
                )
                self._background.add(task)
                task.add_done_callback(self._background.discard)

    @staticmethod
    def _crashed(recipe: Recipe) -> RunError:
        return RunError(
            "browser_crashed",
            "Chrome died while the run was in progress; it is being restarted, retry shortly",
            http_status=502,
            meta={"recipe": recipe.name, "retry_after": 1},
        )

    def _record(self, outcome: str, started: float, info: _RunInfo) -> None:
        self._outcomes[outcome] += 1
        if info.executed:  # latency of runs that reached a browser, not instant rejections
            elapsed_seconds = max(0.0, self._clock() - started)
            self._latencies.append(elapsed_seconds * 1000)
            self._latency_count += 1
            self._latency_sum_seconds += elapsed_seconds
            for idx, bound in enumerate(LATENCY_BUCKETS_SECONDS):
                if elapsed_seconds <= bound:
                    self._latency_buckets[idx] += 1
            self._latency_buckets[-1] += 1

    def stats(self) -> dict[str, Any]:
        window = sorted(self._latencies)

        def percentile(p: float) -> float | None:
            if not window:
                return None
            return round(window[max(0, math.ceil(p / 100 * len(window)) - 1)], 1)

        return {
            "lanes": {
                label: {
                    "running": lane.running,
                    "queued": lane.waiting,
                    "concurrency": lane.concurrency,
                    "queue_depth": lane.queue_depth,
                    "chrome_restarts": lane.holder.restarts,
                    "warm_leases": lane.holder.warm_count,
                }
                for label, lane in self._lanes.items()
            },
            "runs": {"total": sum(self._outcomes.values()), "by_outcome": dict(self._outcomes)},
            "latency_ms": {"p50": percentile(50), "p99": percentile(99), "window": len(window)},
        }

    def prometheus_metrics(self) -> dict[str, Any]:
        """Snapshot of gauges, counters, and cumulative latency histogram for /metrics."""
        return {
            "lanes": {
                label: {
                    "queued": lane.waiting,
                    "chrome_restarts": lane.holder.restarts,
                }
                for label, lane in self._lanes.items()
            },
            "runs": {"total": sum(self._outcomes.values()), "by_outcome": dict(self._outcomes)},
            "latency_histogram": {
                "bounds": LATENCY_BUCKETS_SECONDS,
                "buckets": list(self._latency_buckets),
                "sum_seconds": self._latency_sum_seconds,
                "count": self._latency_count,
            },
        }
