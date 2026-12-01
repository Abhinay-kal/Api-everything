"""The whole stack: HTTP server, real pool, real Chrome, token-gated mock site."""

from __future__ import annotations

import os

import httpx
import pytest
from pydantic import SecretStr

from api_everything.check import check_recipes, daemon_runner, run_locally
from api_everything.config import Config, RateLimitConfig
from api_everything.errors import RunError
from api_everything.mock_site.app import ITEMS
from api_everything.pool import Pool
from api_everything.recipe import Recipe
from api_everything.recipe.loader import LoadedRecipes
from api_everything.server import create_app

FAST = RateLimitConfig(rate_per_second=100_000, burst=100_000, max_wait_seconds=0)
TOKEN = "e2e-token"
BASE = "http://127.0.0.1:8787"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def recipes_for(base: str) -> LoadedRecipes:
    common = {"schema_version": 1, "matcher": {"url_regex": r"/api/items"}}
    items = Recipe.model_validate(
        {
            **common,
            "name": "mock.items",
            "params": {"q": {"required": False, "default": ""}},
            "url": f"{base}/page#/api/items?q={{{{q}}}}",
            "check": {
                "params": {"q": "Item"},
                "expect": [{"path": "$.items", "non_empty": True, "type": "list"}],
            },
        }
    )
    gated = Recipe.model_validate(
        {
            **common,
            "name": "mock.gated",
            "session": "profile:demo",
            "url": f"{base}/page-gated",
            "logged_out_url_regex": r"/login$",
            "check": {"expect": [{"path": "$.items"}]},
        }
    )
    loaded = LoadedRecipes()
    loaded.recipes = {"mock.items": items, "mock.gated": gated}
    return loaded


async def test_the_full_stack_over_http(mock_site, tmp_path):
    config = Config(token=SecretStr(TOKEN), rate_limit=FAST, profiles_dir=tmp_path / "profiles")
    loaded = recipes_for(mock_site)
    app = create_app(config, loaded, pool=Pool(config))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)
    try:
        async with app.router.lifespan_context(app):
            # A real run, with a parameter, over HTTP.
            resp = await client.get("/v1/run/mock.items", params={"q": "item 2"}, headers=AUTH)
            assert resp.status_code == 200, resp.text
            assert resp.json()["data"] == {"items": [ITEMS[1]]}
            assert resp.json()["meta"]["recipe"] == "mock.items"
            assert resp.json()["meta"]["matched_url"].endswith("/api/items?q=*")  # no value shown

            # The same recipe as a POST with a JSON body.
            posted = await client.post("/v1/run/mock.items", json={"q": "item 4"}, headers=AUTH)
            assert posted.json()["data"] == {"items": [ITEMS[3]]}

            # A bad parameter is a 400 that never reaches Chrome.
            bad = await client.get("/v1/run/mock.items", params={"nope": "x"}, headers=AUTH)
            assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_params"

            # A logged-out landing in a profile recipe: 401 naming the exact command.
            gated = await client.get(
                "/v1/run/mock.gated", headers={**AUTH, "X-Deadline-Seconds": "60"}
            )
            assert gated.status_code == 401, gated.text
            assert gated.json()["error"]["code"] == "login_required"
            assert "api-everything login demo" in gated.json()["error"]["message"]

            # A check routed through the daemon uses its Chrome and passes its assertions.
            run = daemon_runner(client, BASE, TOKEN)
            (result,) = await check_recipes([loaded.recipes["mock.items"]], run)
            assert result.ok, result.detail

            # Stats show the runs and Chrome's memory.
            stats = (await client.get("/v1/stats", headers=AUTH)).json()
            assert stats["runs"]["by_outcome"]["ok"] >= 3
            assert stats["runs"]["by_outcome"]["login_required"] == 1
            assert stats["process"]["children_rss_mb"] > 0  # Chrome is counted
            assert set(stats["lanes"]) >= {"none", "profile:demo"}
    except RunError as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"real Chrome is not available: {exc.message}")
    finally:
        await client.aclose()


async def test_checks_without_a_daemon_start_a_private_pool(mock_site):
    config = Config(rate_limit=FAST)
    loaded = recipes_for(mock_site)
    try:
        (result,) = await run_locally(config, loaded, [loaded.recipes["mock.items"]])
    except RunError as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"real Chrome is not available: {exc.message}")
    assert result.ok, result.detail


async def test_the_full_stack_runs_on_managed_chromium_when_the_config_says_so(mock_site):
    config = Config(token=SecretStr(TOKEN), rate_limit=FAST, browser="chromium")
    loaded = recipes_for(mock_site)
    app = create_app(config, loaded, pool=Pool(config))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)
    try:
        async with app.router.lifespan_context(app):
            resp = await client.get("/v1/run/mock.items", params={"q": "item 3"}, headers=AUTH)
            assert resp.status_code == 200, resp.text
            assert resp.json()["data"] == {"items": [ITEMS[2]]}
    except RunError as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"managed Chromium is not available: {exc.message}")
    finally:
        await client.aclose()
