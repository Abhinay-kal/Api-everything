"""Tests for Prometheus /metrics exposition and pool SLO telemetry."""

from __future__ import annotations

import httpx
from pydantic import SecretStr

from api_everything.config import Config
from api_everything.driver import Lease
from api_everything.engine import RunResult
from api_everything.pool import Pool
from api_everything.recipe import Recipe
from api_everything.recipe.loader import LoadedRecipes
from api_everything.server import create_app


class _FakeDriver:
    def __init__(self, alive: bool = True) -> None:
        self._alive = alive
        self.started = False

    async def start(self) -> None:
        self.started = True

    async def stop(self) -> None:
        self.started = False

    def is_alive(self) -> bool:
        return self._alive

    async def open_lease(self) -> Lease:
        return Lease(context=None, page=None)

    async def close_lease(self, lease: Lease) -> None:
        return None


def _recipe(name: str = "shop.search") -> Recipe:
    return Recipe.model_validate(
        {
            "schema_version": 1,
            "name": name,
            "url": "https://shop.example/search",
            "matcher": {"url_regex": "/api/search"},
            "check": {"expect": [{"path": "$.ok"}]},
        }
    )


async def test_metrics_endpoint_exposes_all_slo_metrics():
    now = [0.0]

    async def runner(driver, recipe, params, **kwargs):
        now[0] += 0.2  # 200ms simulated lease latency
        return RunResult(data={"ok": True}, meta={"recipe": recipe.name, "status": 200})

    pool = Pool(
        Config(),
        driver_factory=lambda: _FakeDriver(),
        runner=runner,
        clock=lambda: now[0],
    )
    await pool.start()
    try:
        loaded = LoadedRecipes(recipes={"shop.search": _recipe()})
        app = create_app(Config(), loaded, pool=pool)
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        )

        assert (await client.get("/v1/run/shop.search")).status_code == 200
        resp = await client.get("/metrics")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/plain; version=0.0.4")

        body = resp.text
        assert 'browser_pool_queue_depth{lane="none"} 0' in body
        assert 'browser_crash_restarts_total{lane="none"} 0' in body
        assert "recipe_success_rate 1.000000" in body
        assert 'api_everything_runs_total{outcome="ok"} 1' in body
        # 200ms fits in 0.25s+ buckets, not in 0.05s or 0.1s
        assert 'browser_lease_latency_seconds_bucket{le="0.1"} 0' in body
        assert 'browser_lease_latency_seconds_bucket{le="0.25"} 1' in body
        assert 'browser_lease_latency_seconds_bucket{le="+Inf"} 1' in body
        assert "browser_lease_latency_seconds_count 1" in body
    finally:
        await pool.stop()


async def test_metrics_endpoint_respects_token_and_host_guard():
    loaded = LoadedRecipes(recipes={"shop.search": _recipe()})

    # Without token: non-loopback Host header is rejected
    pool_no_token = Pool(Config(), driver_factory=lambda: _FakeDriver())
    app_no_token = create_app(Config(), loaded, pool=pool_no_token)
    client_no_token = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_no_token), base_url="http://evil.example"
    )
    assert (await client_no_token.get("/metrics")).status_code == 403

    # With token: Bearer auth required
    cfg = Config(token=SecretStr("secret-token"))
    pool_token = Pool(cfg, driver_factory=lambda: _FakeDriver())
    app_token = create_app(cfg, loaded, pool=pool_token)
    client_token = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_token), base_url="http://127.0.0.1"
    )
    assert (await client_token.get("/metrics")).status_code == 401
    assert (
        await client_token.get("/metrics", headers={"Authorization": "Bearer secret-token"})
    ).status_code == 200
