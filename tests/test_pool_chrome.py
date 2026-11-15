"""The pool with real Chrome and the mock site. Few tests: each one starts a real browser."""

from __future__ import annotations

import asyncio
import os
import time

import pytest

from api_everything.config import Config, PoolConfig, RateLimitConfig
from api_everything.errors import RunError
from api_everything.mock_site.app import ITEMS
from api_everything.pool import Pool
from api_everything.recipe import Recipe

FAST = RateLimitConfig(rate_per_second=100_000, burst=100_000, max_wait_seconds=0)


def mock_recipe(base: str, session: str = "none") -> Recipe:
    return Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "mock.items",
            "session": session,
            "url": f"{base}/page#/api/items",
            "matcher": {"url_regex": r"/api/items"},
            "check": {"expect": [{"path": "$.items"}]},
        }
    )


async def start_or_skip(pool: Pool) -> None:
    try:
        await pool.start()
    except RunError as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"real Chrome is not available: {exc.message}")


async def test_concurrent_runs_share_one_chrome_and_a_dead_chrome_is_replaced(mock_site):
    pool = Pool(Config(pool=PoolConfig(none_size=4, queue_depth=8), rate_limit=FAST))
    await start_or_skip(pool)
    try:
        recipe = mock_recipe(mock_site)
        results = await asyncio.gather(*(pool.run(recipe, deadline_seconds=60) for _ in range(8)))
        assert all(result.data == {"items": ITEMS} for result in results)
        stats = pool.stats()
        assert stats["runs"]["by_outcome"] == {"ok": 8}
        assert stats["lanes"]["none"]["chrome_restarts"] == 0  # eight runs, one Chrome

        # Kill Chrome while idle, the way a crash or an OS cleanup would.
        holder = pool._lanes["none"].holder
        await holder._current.driver._browser.close()
        assert not holder._current.driver.is_alive()

        again = await pool.run(recipe, deadline_seconds=60)
        assert again.data == {"items": ITEMS}  # the pool noticed and started a new Chrome
        assert pool.stats()["lanes"]["none"]["chrome_restarts"] == 1
    finally:
        await pool.stop()


async def test_a_profile_run_uses_its_own_persistent_chrome(mock_site, tmp_path):
    config = Config(profiles_dir=tmp_path / "profiles", rate_limit=FAST)
    pool = Pool(config)
    await start_or_skip(pool)
    try:
        result = await pool.run(mock_recipe(mock_site, "profile:demo"), deadline_seconds=90)
        assert result.data == {"items": ITEMS}
        assert (tmp_path / "profiles" / "demo").is_dir()  # Chrome created the profile there
        lanes = pool.stats()["lanes"]
        assert set(lanes) == {"none", "profile:demo"}
        assert lanes["profile:demo"]["concurrency"] == 1
    finally:
        await pool.stop()


async def wait_for_warm(pool: Pool, count: int, seconds: float = 90) -> None:
    deadline = asyncio.get_running_loop().time() + seconds
    while pool.stats()["lanes"]["none"]["warm_leases"] < count:
        assert asyncio.get_running_loop().time() < deadline, "leases were never warmed"
        await asyncio.sleep(0.2)


async def test_ready_leases_with_real_chrome_are_isolated_single_use_and_replenished(mock_site):
    pool = Pool(Config(pool=PoolConfig(warm_leases=2), rate_limit=FAST))
    await start_or_skip(pool)
    try:
        await wait_for_warm(pool, 2)
        holder = pool._lanes["none"].holder

        # Two ready leases are two separate contexts: nothing leaks between runs.
        a, b = holder._current.warm
        await a.context.add_cookies([{"name": "k", "value": "v", "url": mock_site}])
        assert await b.context.cookies() == []

        # A run uses one of them and the pool opens a replacement; the used one is gone.
        result = await pool.run(mock_recipe(mock_site), deadline_seconds=60)
        assert result.data == {"items": ITEMS}
        await wait_for_warm(pool, 2)
        ready = holder._current.warm
        assert len(ready) == 2
        assert len([lease for lease in (a, b) if lease in ready]) == 1  # one was used up
    finally:
        await pool.stop()


async def test_a_warm_run_skips_the_page_creation_cost(mock_site):
    """The point of pre-warming: a run is faster when a ready lease is already waiting."""
    warm = Pool(Config(pool=PoolConfig(warm_leases=1), rate_limit=FAST))
    cold = Pool(Config(pool=PoolConfig(warm_leases=0), rate_limit=FAST))
    await start_or_skip(warm)
    await start_or_skip(cold)
    try:
        recipe = mock_recipe(mock_site)
        await warm.run(recipe, deadline_seconds=60)  # both Chromes have served once
        await cold.run(recipe, deadline_seconds=60)
        timings: dict[str, list[float]] = {"warm": [], "cold": []}
        for _ in range(7):
            await wait_for_warm(warm, 1)  # a ready lease is waiting before every warm run
            for name, pool in (("warm", warm), ("cold", cold)):
                started = time.perf_counter()
                await pool.run(recipe, deadline_seconds=60)  # end to end, lease included
                timings[name].append((time.perf_counter() - started) * 1000)
        median = {name: sorted(values)[len(values) // 2] for name, values in timings.items()}
        assert median["warm"] < median["cold"], (
            f"warm {median['warm']:.0f} ms vs cold {median['cold']:.0f} ms"
        )
    finally:
        await warm.stop()
        await cold.stop()
