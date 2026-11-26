"""The pool's behaviour, with fake browsers and a fake runner so nothing needs real Chrome."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from api_everything.config import Config, DeadlineConfig, PoolConfig, RateLimitConfig
from api_everything.driver import (
    BrowserDriver,
    BrowserNotInstalled,
    ChromeDriver,
    ChromiumDriver,
    Lease,
)
from api_everything.engine import RunResult
from api_everything.errors import RunError
from api_everything.pool import Pool
from api_everything.ratelimit import RateLimiter
from api_everything.recipe import Recipe

pytestmark = pytest.mark.timeout(20)  # these tests use no browser; they are quick or broken

FAST = RateLimitConfig(rate_per_second=100_000, burst=100_000, max_wait_seconds=0)


class FakeDriver(BrowserDriver):
    def __init__(
        self, name: str, events: list[str], *, fail_start: bool = False, missing: bool = False
    ) -> None:
        self.name = name
        self.events = events
        self.fail_start = fail_start
        self.missing = missing  # start() fails because the browser is not installed
        self.alive = False
        self.stopped = False
        self.opened = 0  # leases opened on this browser
        self.closed = 0  # leases released
        self.fail_opens = 0  # make this many open_lease calls fail

    async def open_lease(self) -> Lease:
        if self.fail_opens > 0:
            self.fail_opens -= 1
            raise OSError("cannot open a page")
        self.opened += 1
        return Lease(context=None, page=None)  # the fake runner never touches a page

    async def close_lease(self, lease: Lease) -> None:
        self.closed += 1

    async def start(self) -> None:
        self.events.append(f"start {self.name}")
        if self.missing:
            raise BrowserNotInstalled("Fake browser", "Run `install-it` once.")
        if self.fail_start:
            raise OSError("no chrome here")
        self.alive = True

    async def stop(self) -> None:
        self.events.append(f"stop {self.name}")
        self.alive = False
        self.stopped = True

    def is_alive(self) -> bool:
        return self.alive

    def lease_context(self):  # the fake runner never opens a page
        raise NotImplementedError


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Harness:
    """A pool wired to fake drivers, plus the handles tests need to steer and observe it."""

    def __init__(
        self, *, pool=None, deadline=None, rate=FAST, clock=None, fail_start=False, missing=False,
        profiles=None,
    ):
        self.events: list[str] = []
        self.drivers: list[FakeDriver] = []
        self.profile_dirs: list[Path] = []
        self.attach_calls: list[tuple[str, str]] = []
        self.calls: list[dict] = []
        self.gate = asyncio.Event()  # runs given {"hold": "1"} wait here until it is set
        self.fail_start = fail_start
        self.missing = missing
        self.fail_opens = 0  # applied to the next driver created
        self.clock = clock or FakeClock()
        self.config = Config(
            pool=pool or PoolConfig(),
            deadline=deadline or DeadlineConfig(),
            rate_limit=rate,
            profiles=profiles or {},
        )
        self.pool = Pool(
            self.config,
            driver_factory=lambda: self._make("c"),
            profile_driver_factory=self._make_profile,
            attach_driver_factory=self._make_attach,
            runner=self._runner,
            limiter=RateLimiter(self.config.rate_limit_for, clock=self.clock),
            clock=self.clock,
        )

    def _make(self, prefix: str) -> FakeDriver:
        name = f"{prefix}{len(self.drivers) + 1}"
        driver = FakeDriver(name, self.events, fail_start=self.fail_start, missing=self.missing)
        driver.fail_opens, self.fail_opens = self.fail_opens, 0
        self.drivers.append(driver)
        return driver

    def _make_attach(self, url: str, name: str) -> FakeDriver:
        self.attach_calls.append((url, name))
        return self._make("a")

    def _make_profile(self, directory: Path) -> FakeDriver:
        self.profile_dirs.append(directory)
        return self._make("p")

    async def _runner(
        self, driver, recipe, params, *, limits, deadline_seconds, allow_eval, hook, lease
    ):
        params = params or {}
        self.calls.append(
            {
                "driver": driver,
                "recipe": recipe.name,
                "deadline": deadline_seconds,
                "hook": hook,
                "lease": lease,
            }
        )
        if "hold" in params:
            await self.gate.wait()
        if "advance" in params:
            self.clock.now += float(params["advance"])
        if "crash" in params:
            driver.alive = False
            raise RunError("action_failed", "the page went away")
        if "login" in params:
            raise RunError("login_required", "logged out; run `api-everything login x`",
                           http_status=401, meta={"recipe": recipe.name})
        if "boom" in params:
            raise KeyError("secret-detail")
        return RunResult(data={"ok": True}, meta={"recipe": recipe.name})


CONTROLS = ("hold", "advance", "crash", "boom", "login")  # optional params the fake runner obeys


def make_recipe(session="none", host="example.com", name="mock.items", eval_=False) -> Recipe:
    query = "&".join(f"{c}={{{{{c}}}}}" for c in CONTROLS)
    data = {
        "schema_version": 1,
        "name": name,
        "session": session,
        "params": {c: {"required": False} for c in CONTROLS},
        "url": f"https://{host}/x?{query}",
        "matcher": {"url_regex": "/api"},
        "check": {"expect": [{"path": "$.x"}]},
    }
    if eval_:
        data["actions"] = [{"action": "eval", "script": "1"}]
    return Recipe.model_validate(data)


async def settle() -> None:
    """Let other tasks run until they are all waiting on something."""
    for _ in range(10):
        await asyncio.sleep(0)
    await asyncio.sleep(0.02)


def start(h: Harness, recipe=None, params=None, **kwargs) -> asyncio.Task:
    return asyncio.ensure_future(h.pool.run(recipe or make_recipe(), params, **kwargs))


# --- the lane: concurrency, queue, backpressure ----------------------------------------


async def test_a_lane_runs_n_at_once_queues_m_and_turns_the_rest_away():
    h = Harness(pool=PoolConfig(none_size=2, queue_depth=1))
    running = [start(h, params={"hold": 1}) for _ in range(3)]  # 2 run, 1 waits
    await settle()
    assert len(h.calls) == 2
    stats = h.pool.stats()["lanes"]["none"]
    assert (stats["running"], stats["queued"]) == (2, 1)

    with pytest.raises(RunError) as err:  # the fourth finds the line full
        await h.pool.run(make_recipe(), {"hold": 1})
    assert err.value.code == "queue_full"
    assert err.value.http_status == 429
    assert err.value.meta["retry_after"] == 1

    h.gate.set()
    results = await asyncio.gather(*running)
    assert [r.data for r in results] == [{"ok": True}] * 3  # everything accepted completed


async def test_everything_accepted_eventually_completes_when_capacity_frees_up():
    h = Harness(pool=PoolConfig(none_size=2, queue_depth=3))
    tasks = [start(h, params={"hold": 1}) for _ in range(5)]
    await settle()
    assert len(h.calls) == 2
    h.gate.set()
    results = await asyncio.gather(*tasks)
    assert [r.data for r in results] == [{"ok": True}] * 5
    assert len(h.calls) == 5
    lane = h.pool.stats()["lanes"]["none"]
    assert (lane["running"], lane["queued"]) == (0, 0)


async def test_a_rejected_run_does_not_leak_a_slot():
    h = Harness(pool=PoolConfig(none_size=1, queue_depth=0))
    first = start(h, params={"hold": 1})
    await settle()
    for _ in range(5):
        with pytest.raises(RunError, match="at capacity"):
            await h.pool.run(make_recipe())
    h.gate.set()
    await first
    assert (await h.pool.run(make_recipe())).data == {"ok": True}  # capacity is intact


# --- the single deadline ---------------------------------------------------------------


async def test_waiting_in_the_queue_past_the_deadline_is_a_429_not_a_504():
    h = Harness(pool=PoolConfig(none_size=1, queue_depth=5))
    first = start(h, params={"hold": 1})
    await settle()
    with pytest.raises(RunError) as err:
        await h.pool.run(make_recipe(), deadline_seconds=0.15)
    assert err.value.code == "queue_timeout"
    assert err.value.http_status == 429
    assert h.pool.stats()["lanes"]["none"]["queued"] == 0  # it left the line
    h.gate.set()
    await first


async def test_the_runner_gets_only_what_is_left_of_the_deadline():
    h = Harness(pool=PoolConfig(none_size=1, queue_depth=5))
    first = start(h, params={"hold": 1})
    await settle()
    second = start(h, deadline_seconds=5.0)
    await settle()
    h.clock.now += 3.0  # three seconds pass while the second run waits in line
    h.gate.set()
    await asyncio.gather(first, second)
    waited = h.calls[1]["deadline"]
    assert 1.9 < waited < 2.1  # 5s minus the 3s spent waiting


async def test_the_deadline_is_capped_by_the_server_maximum_but_may_be_lowered():
    h = Harness(deadline=DeadlineConfig(default_seconds=30, max_seconds=60))
    await h.pool.run(make_recipe())
    await h.pool.run(make_recipe(), deadline_seconds=500)
    await h.pool.run(make_recipe(), deadline_seconds=2)
    assert [round(c["deadline"]) for c in h.calls] == [30, 60, 2]


# --- the rate limiter gate -------------------------------------------------------------


async def test_a_rate_limited_run_is_a_429_and_frees_its_slot():
    slow = RateLimitConfig(rate_per_second=0.001, burst=1, max_wait_seconds=0)
    h = Harness(rate=slow, pool=PoolConfig(none_size=1, queue_depth=0))
    await h.pool.run(make_recipe())  # uses the one allowed slot for this host
    with pytest.raises(RunError) as err:
        await h.pool.run(make_recipe())
    assert err.value.code == "rate_limited"
    assert err.value.http_status == 429
    lane = h.pool.stats()["lanes"]["none"]
    assert lane["running"] == 0  # the rejection did not hold the lane
    assert (await h.pool.run(make_recipe(host="other.com"))).data == {"ok": True}


# --- warm leases ------------------------------------------------------------------------


async def test_ready_leases_are_opened_in_advance_and_topped_up_after_each_run():
    h = Harness(pool=PoolConfig(warm_leases=2))
    await h.pool.start()
    await settle()
    chrome = h.drivers[0]
    assert chrome.opened == 2 and h.pool.stats()["lanes"]["none"]["warm_leases"] == 2

    await h.pool.run(make_recipe())
    await settle()
    assert h.calls[0]["lease"] is not None
    assert chrome.opened == 3  # one was handed out, one opened to replace it
    assert chrome.closed == 1  # and the used one was released afterwards
    assert h.pool.stats()["lanes"]["none"]["warm_leases"] == 2


async def test_ready_leases_are_opened_only_while_idle_never_during_a_burst():
    """Opening pages slows pages that are navigating, so a busy Chrome must not refill."""
    h = Harness(pool=PoolConfig(none_size=3, queue_depth=5, warm_leases=2))
    await h.pool.start()
    await settle()
    chrome = h.drivers[0]
    assert chrome.opened == 2  # filled while idle

    busy = [start(h, params={"hold": 1}) for _ in range(3)]  # three runs in flight
    await settle()
    assert chrome.opened == 3  # two ready leases used, one opened on demand, NO refills

    h.gate.set()
    await asyncio.gather(*busy)
    await settle()
    assert chrome.opened == 5  # the moment it went quiet, it topped up to two ready again
    assert h.pool.stats()["lanes"]["none"]["warm_leases"] == 2


async def test_every_run_gets_its_own_lease_that_is_never_reused():
    h = Harness(pool=PoolConfig(warm_leases=2))
    await h.pool.start()
    await settle()
    for _ in range(5):
        await h.pool.run(make_recipe())
        await settle()
    leases = [c["lease"] for c in h.calls]
    assert len({id(lease) for lease in leases}) == 5  # five runs, five different leases


async def test_with_pre_warming_off_a_lease_is_opened_when_a_run_needs_it():
    h = Harness(pool=PoolConfig(warm_leases=0))
    await h.pool.start()
    await settle()
    chrome = h.drivers[0]
    assert chrome.opened == 0
    await h.pool.run(make_recipe())
    await h.pool.run(make_recipe())
    await settle()
    assert (chrome.opened, chrome.closed) == (2, 2)


async def test_a_lease_is_released_even_when_the_run_fails():
    h = Harness(pool=PoolConfig(warm_leases=0))
    with pytest.raises(RunError):
        await h.pool.run(make_recipe(), {"crash": 1})
    await settle()
    assert h.drivers[0].opened == 1 and h.drivers[0].closed == 1


async def test_a_failed_refill_does_not_break_runs_they_open_a_lease_on_demand():
    h = Harness(pool=PoolConfig(warm_leases=2))
    h.fail_opens = 1  # the very first open_lease call fails
    await h.pool.start()
    await settle()
    assert h.drivers[0].opened == 0  # the refill gave up quietly
    assert (await h.pool.run(make_recipe())).data == {"ok": True}  # on-demand open works


async def test_a_replaced_chrome_closes_its_ready_leases_and_never_hands_them_out():
    h = Harness(pool=PoolConfig(warm_leases=2, recycle_after_runs=1))
    await h.pool.start()
    await settle()
    await h.pool.run(make_recipe())  # run 1 on c1
    await h.pool.run(make_recipe())  # c1 is due: this moves to c2
    await settle()
    first, second = h.drivers[0], h.drivers[1]
    assert first.stopped and first.opened == first.closed  # nothing left open on the old one
    assert h.calls[1]["driver"] is second
    assert second.opened >= 2  # the new Chrome started warming its own


async def test_profile_lanes_do_not_pre_warm():
    h = Harness(pool=PoolConfig(warm_leases=3))
    await h.pool.run(make_recipe(session="profile:a"))
    await settle()
    profile = next(d for d in h.drivers if d.name.startswith("p"))
    assert profile.opened == 1  # only the lease the run itself needed


async def test_stopping_the_pool_releases_the_ready_leases():
    h = Harness(pool=PoolConfig(warm_leases=2))
    await h.pool.start()
    await settle()
    await h.pool.stop()
    assert h.drivers[0].opened == h.drivers[0].closed == 2


# --- fail fast --------------------------------------------------------------------------


async def test_bad_params_fail_instantly_without_using_a_slot_a_token_or_chrome():
    slow = RateLimitConfig(rate_per_second=0.001, burst=1, max_wait_seconds=0)
    h = Harness(rate=slow, pool=PoolConfig(none_size=1, queue_depth=0))
    await h.pool.run(make_recipe())  # spends the only rate-limit token for example.com
    calls_before, drivers_before = len(h.calls), len(h.drivers)

    with pytest.raises(RunError) as err:
        await h.pool.run(make_recipe(), {"not_a_param": 1})
    # invalid_params, not rate_limited: the limiter was never consulted
    assert (err.value.code, err.value.http_status) == ("invalid_params", 400)
    assert len(h.calls) == calls_before and len(h.drivers) == drivers_before
    assert h.pool.stats()["lanes"]["none"]["running"] == 0


async def test_bad_params_are_rejected_even_when_the_lane_is_full():
    h = Harness(pool=PoolConfig(none_size=1, queue_depth=0))
    busy = start(h, params={"hold": 1})
    await settle()
    with pytest.raises(RunError) as err:
        await h.pool.run(make_recipe(), {"nope": 1})
    assert err.value.code == "invalid_params"  # not queue_full: it never tried for a place
    h.gate.set()
    await busy


async def test_a_forbidden_eval_is_refused_before_any_waiting():
    h = Harness(pool=PoolConfig(none_size=1, queue_depth=0))
    busy = start(h, params={"hold": 1})
    await settle()
    with pytest.raises(RunError) as err:
        await h.pool.run(make_recipe(eval_=True))
    assert (err.value.code, err.value.http_status) == ("eval_not_allowed", 403)
    h.gate.set()
    await busy


# --- recycling -------------------------------------------------------------------------


async def test_chrome_is_replaced_after_n_runs_and_the_old_one_is_stopped():
    h = Harness(pool=PoolConfig(recycle_after_runs=2))
    for _ in range(3):
        await h.pool.run(make_recipe())
    await settle()
    assert [d.name for d in h.drivers] == ["c1", "c2"]
    assert [c["driver"].name for c in h.calls] == ["c1", "c1", "c2"]
    assert h.drivers[0].stopped and not h.drivers[1].stopped
    assert h.pool.stats()["lanes"]["none"]["chrome_restarts"] == 1


async def test_chrome_is_replaced_after_n_minutes():
    h = Harness(pool=PoolConfig(recycle_after_minutes=10))
    await h.pool.run(make_recipe())
    h.clock.now += 9 * 60
    await h.pool.run(make_recipe())
    assert len(h.drivers) == 1
    h.clock.now += 2 * 60
    await h.pool.run(make_recipe())
    assert len(h.drivers) == 2


async def test_an_old_chrome_finishes_its_in_flight_run_before_it_is_stopped():
    h = Harness(pool=PoolConfig(none_size=3, recycle_after_runs=2))
    in_flight = start(h, params={"hold": 1})  # run 1 on c1, still going
    await settle()
    await h.pool.run(make_recipe())  # run 2 on c1
    await h.pool.run(make_recipe())  # run 3: c1 is due, so it moves to a fresh c2
    await settle()
    assert [d.name for d in h.drivers] == ["c1", "c2"]
    assert not h.drivers[0].stopped  # run 1 is still using it
    h.gate.set()
    await in_flight
    await settle()
    assert h.drivers[0].stopped  # drained, so now it is stopped


# --- crashes and start failures --------------------------------------------------------


async def test_a_crash_is_a_502_and_the_next_run_gets_a_fresh_chrome():
    h = Harness()
    with pytest.raises(RunError) as err:
        await h.pool.run(make_recipe(), {"crash": 1})
    assert err.value.code == "browser_crashed"
    assert err.value.http_status == 502
    assert (await h.pool.run(make_recipe())).data == {"ok": True}
    await settle()
    assert [d.name for d in h.drivers] == ["c1", "c2"]
    assert h.drivers[0].stopped
    assert h.pool.stats()["lanes"]["none"]["chrome_restarts"] == 1


async def test_an_unexpected_error_with_a_healthy_chrome_is_a_500_without_details():
    h = Harness()
    with pytest.raises(RunError) as err:
        await h.pool.run(make_recipe(), {"boom": 1})
    assert err.value.code == "internal_error"
    assert err.value.http_status == 500
    assert "KeyError" in err.value.message  # the type is reported...
    assert "secret-detail" not in err.value.message  # ...but never the details
    assert len(h.drivers) == 1  # a healthy Chrome is not replaced


async def test_a_chrome_that_will_not_start_is_a_503_with_a_growing_backoff():
    h = Harness(fail_start=True)

    def attempts() -> int:
        return len([event for event in h.events if event.startswith("start ")])

    with pytest.raises(RunError) as err:
        await h.pool.run(make_recipe())
    assert (err.value.code, err.value.http_status) == ("browser_unavailable", 503)
    assert attempts() == 1

    with pytest.raises(RunError) as err:  # straight away: refused without trying Chrome again
        await h.pool.run(make_recipe())
    assert err.value.code == "browser_unavailable" and attempts() == 1

    h.clock.now += 1.0  # the first backoff (1s) has passed
    with pytest.raises(RunError):
        await h.pool.run(make_recipe())
    assert attempts() == 2

    h.clock.now += 1.0  # only 1s of the new 2s backoff
    with pytest.raises(RunError):
        await h.pool.run(make_recipe())
    assert attempts() == 2

    h.clock.now += 1.0  # the 2s backoff is over
    h.fail_start = False  # the next Chrome the factory makes starts fine
    assert (await h.pool.run(make_recipe())).data == {"ok": True}  # recovered
    assert attempts() == 3


async def test_a_missing_browser_is_a_503_that_names_the_fix_and_is_never_backed_off():
    h = Harness(missing=True)

    def attempts() -> int:
        return len([event for event in h.events if event.startswith("start ")])

    for expected in (1, 2, 3):  # every run tries again at once: waiting cannot install a browser
        with pytest.raises(RunError) as err:
            await h.pool.run(make_recipe())
        assert (err.value.code, err.value.http_status) == ("browser_not_installed", 503)
        assert "Run `install-it` once." in err.value.message
        assert "retry_after" not in err.value.meta
        assert attempts() == expected

    h.missing = False  # the user installed it
    assert (await h.pool.run(make_recipe())).data == {"ok": True}


ATTACH = {"reddit": {"attach": "http://127.0.0.1:9333"}}


async def test_an_attached_profile_connects_instead_of_launching_a_chrome():
    h = Harness(profiles=ATTACH)
    await h.pool.run(make_recipe("profile:reddit"))
    await h.pool.run(make_recipe("profile:other"))
    assert h.attach_calls == [("http://127.0.0.1:9333", "reddit")]
    assert [p.name for p in h.profile_dirs] == ["other"]  # a plain profile still launches


async def test_a_logged_out_attached_profile_points_at_the_chrome_command_not_login():
    h = Harness(profiles=ATTACH)
    with pytest.raises(RunError) as err:
        await h.pool.run(make_recipe("profile:reddit"), {"login": "1"})
    assert err.value.code == "login_required" and err.value.http_status == 401
    assert "api-everything chrome reddit" in err.value.message
    assert "api-everything login" not in err.value.message
    assert err.value.meta == {"recipe": "mock.items"}

    plain = Harness()  # a daemon-launched profile keeps the original message
    with pytest.raises(RunError) as err:
        await plain.pool.run(make_recipe("profile:reddit"), {"login": "1"})
    assert "api-everything login" in err.value.message


async def test_a_chrome_that_is_not_running_says_how_to_start_it_and_is_retried_later():
    from api_everything.driver import BrowserNotRunning

    h = Harness(profiles=ATTACH)

    class NotRunning(FakeDriver):
        async def start(self):
            self.events.append(f"start {self.name}")
            raise BrowserNotRunning("no Chrome is attached; start `api-everything chrome reddit`")

    h._make_attach = lambda url, name: NotRunning("a", h.events)  # noqa: ARG005
    h.pool._attach_factory = h._make_attach
    with pytest.raises(RunError) as err:
        await h.pool.run(make_recipe("profile:reddit"))
    assert (err.value.code, err.value.http_status) == ("browser_unavailable", 503)
    assert "api-everything chrome reddit" in err.value.message
    assert err.value.meta["retry_after"] >= 1  # the user may start it a moment later


def test_the_shared_lane_uses_the_browser_named_in_the_config():
    assert Pool(Config())._driver_factory is ChromeDriver
    assert Pool(Config(browser="chromium"))._driver_factory is ChromiumDriver


# --- profile lanes ---------------------------------------------------------------------


async def test_each_profile_has_its_own_serial_lane_apart_from_the_shared_one():
    h = Harness(pool=PoolConfig(none_size=2, profile_concurrency=1, queue_depth=1))
    a1 = start(h, make_recipe(session="profile:a"), {"hold": 1})
    a2 = start(h, make_recipe(session="profile:a"))  # waits behind a1
    b1 = start(h, make_recipe(session="profile:b"), {"hold": 1})  # independent of a
    n1 = start(h, make_recipe(), {"hold": 1})  # the shared lane is independent too
    await settle()
    assert [c["recipe"] for c in h.calls] == ["mock.items"] * 3  # a1, b1, n1 started; a2 waits
    lanes = h.pool.stats()["lanes"]
    assert (lanes["profile:a"]["running"], lanes["profile:a"]["queued"]) == (1, 1)
    assert (lanes["profile:b"]["running"], lanes["none"]["running"]) == (1, 1)

    with pytest.raises(RunError) as err:  # profile:a's line is full
        await h.pool.run(make_recipe(session="profile:a"))
    assert err.value.code == "queue_full" and err.value.meta["lane"] == "profile:a"

    h.gate.set()
    await asyncio.gather(a1, a2, b1, n1)
    assert [p.name for p in h.profile_dirs] == ["a", "b"]  # one driver per profile
    assert h.profile_dirs[0] == h.config.profile_dir("a")


async def test_a_profile_chrome_is_fully_stopped_before_its_replacement_starts():
    h = Harness(pool=PoolConfig(recycle_after_runs=1))
    recipe = make_recipe(session="profile:a")
    await h.pool.run(recipe)
    await h.pool.run(recipe)  # the first Chrome is due: one Chrome per profile directory
    assert h.events == ["start p1", "stop p1", "start p2"]


async def test_profile_chromes_start_lazily_not_with_the_pool():
    h = Harness()
    await h.pool.start()
    assert h.events == ["start c1"]  # the shared Chrome is warm; no profile is touched
    await h.pool.run(make_recipe(session="profile:a"))
    assert h.events == ["start c1", "start p2"]


# --- stats, lifecycle ------------------------------------------------------------------


async def test_stats_count_outcomes_and_report_latency_percentiles():
    h = Harness()
    for i in range(1, 11):
        await h.pool.run(make_recipe(), {"advance": i * 0.1})  # runs take 100ms ... 1000ms
    stats = h.pool.stats()
    assert stats["runs"] == {"total": 10, "by_outcome": {"ok": 10}}
    assert stats["latency_ms"] == {"p50": 500.0, "p99": 1000.0, "window": 10}


async def test_instant_rejections_are_counted_but_not_in_the_latency_window():
    h = Harness(pool=PoolConfig(none_size=1, queue_depth=0))
    first = start(h, params={"hold": 1})
    await settle()
    with pytest.raises(RunError):
        await h.pool.run(make_recipe())
    h.gate.set()
    await first
    stats = h.pool.stats()
    assert stats["runs"]["by_outcome"] == {"queue_full": 1, "ok": 1}
    assert stats["latency_ms"]["window"] == 1  # only the run that reached a browser


async def test_latency_percentiles_are_empty_before_any_run():
    assert Harness().pool.stats()["latency_ms"] == {"p50": None, "p99": None, "window": 0}


async def test_stop_shuts_every_browser_down():
    h = Harness()
    await h.pool.start()
    await h.pool.run(make_recipe(session="profile:a"))
    await h.pool.stop()
    assert all(d.stopped for d in h.drivers)


async def test_a_hook_is_handed_to_the_runner():
    h = Harness()

    def hook(data, params):
        return data

    await h.pool.run(make_recipe(), hook=hook)
    assert h.calls[0]["hook"] is hook
