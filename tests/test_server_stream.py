"""`GET /v1/stream/{name}` must obey the same rules as `/v1/run/{name}`.

Real HTTP app, real pool, real Chrome, local mock site.
"""

from __future__ import annotations

import asyncio
import json
import logging
import socket
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn
from pydantic import SecretStr

from api_everything.config import Config, PoolConfig, RateLimitConfig
from api_everything.driver import BrowserNotInstalled, ChromeDriver, ChromeProfileDriver
from api_everything.pool import Pool
from api_everything.recipe import Recipe
from api_everything.recipe.loader import LoadedRecipes
from api_everything.server import create_app

pytestmark = pytest.mark.timeout(90)

FAST = RateLimitConfig(rate_per_second=100_000, burst=100_000, max_wait_seconds=0)
ONE_ONLY = RateLimitConfig(rate_per_second=0.001, burst=1, max_wait_seconds=0)
TOKEN = "e2e-token"
BASE = "http://127.0.0.1:8787"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def make_recipe(name: str, url: str, matcher: str = r"/api/items", **extra) -> Recipe:
    return Recipe.model_validate(
        {
            "schema_version": 1,
            "name": name,
            "url": url,
            "matcher": {"url_regex": matcher},
            "check": {"expect": [{"path": "$.items"}]},
            **extra,
        }
    )


def lines_of(resp: httpx.Response) -> list[dict]:
    return [json.loads(line) for line in resp.text.splitlines()]


def recipes_for(base: str) -> list[Recipe]:
    return [
        make_recipe("mock.items", f"{base}/page#/api/items"),
        make_recipe("mock.broken", f"{base}/page#/api/error", r"/api/error"),
        make_recipe("mock.never", f"{base}/page-empty", r"/api/never", deadline_seconds=3),
        make_recipe(
            "mock.needs", f"{base}/page#/api/items?q={{{{q}}}}",
            params={"q": {"type": "string"}},
            check={"params": {"q": "x"}, "expect": [{"path": "$.items"}]},
        ),
        make_recipe(
            "mock.gated", f"{base}/page-gated", session="profile:demo",
            logged_out_url_regex=r"/login$",
        ),
        make_recipe("mock.hooked", f"{base}/page#/api/items", hook="redact"),
        # `collect: all`: the page fetches two answers; `slow` then stays busy for 10 seconds.
        make_recipe("mock.dual", f"{base}/page-dual", r"/api/dual", collect="all"),
        make_recipe(
            "mock.slow", f"{base}/page-dual", r"/api/dual", collect="all",
            actions=[{"action": "wait", "ms": 10_000}], deadline_seconds=30,
        ),
        make_recipe(
            "mock.cut", f"{base}/page-dual", r"/api/dual", collect="all",
            actions=[{"action": "wait", "ms": 10_000}], deadline_seconds=4,
        ),
        make_recipe(
            "mock.listhook", f"{base}/page-dual", r"/api/dual", collect="all", hook="redact"
        ),
    ]


@asynccontextmanager
async def serving(mock_site: str, config: Config, pool: Pool | None = None):
    loaded = LoadedRecipes()
    loaded.recipes = {r.name: r for r in recipes_for(mock_site)}
    pool = pool or Pool(config)
    app = create_app(config, loaded, pool=pool)
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=BASE, headers=AUTH, timeout=60
    )
    async with app.router.lifespan_context(app), client:
        yield client, pool


@pytest.fixture
def settings(tmp_path):
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "redact.py").write_text("def transform(data, params):\n    return 'redacted'\n")

    def make(**overrides) -> Config:
        return Config(
            **{
                "token": SecretStr(TOKEN),
                "rate_limit": FAST,
                "profiles_dir": tmp_path / "profiles",
                "hooks_dir": hooks,
                **overrides,
            }
        )

    return make


async def test_stream_obeys_the_rate_limit(mock_site, settings):
    async with serving(mock_site, settings(rate_limit=ONE_ONLY)) as (client, _):
        assert (await client.get("/v1/stream/mock.items")).status_code == 200
        resp = await client.get("/v1/stream/mock.items")
        assert resp.status_code == 429, f"{resp.status_code} {resp.text[:200]!r}"
        assert resp.json()["error"]["code"] == "rate_limited"
        # One budget for the site, whichever endpoint asks.
        assert (await client.get("/v1/run/mock.items")).status_code == 429


async def test_stream_waits_in_the_bounded_queue(mock_site, settings, monkeypatch):
    launched = []
    real_start = ChromeDriver.start

    async def counting_start(self):
        launched.append(1)
        await real_start(self)

    monkeypatch.setattr(ChromeDriver, "start", counting_start)
    config = settings(pool=PoolConfig(none_size=1, queue_depth=0))
    async with serving(mock_site, config) as (client, _):
        responses = await asyncio.gather(
            *(client.get("/v1/stream/mock.never") for _ in range(4))
        )
        codes = sorted(r.json()["error"]["code"] for r in responses)
        # One runs (and times out on this page); the rest are turned away at once.
        assert codes == ["deadline_exceeded"] + ["queue_full"] * 3
        assert len(launched) == 1  # the pool's warm browser, none per request


async def test_stream_is_logged_and_counted(mock_site, settings, caplog):
    async with serving(mock_site, settings()) as (client, pool):
        with caplog.at_level(logging.INFO, logger="api_everything.runs"):
            await client.get("/v1/stream/mock.items")
        lines = [r.message for r in caplog.records if r.name == "api_everything.runs"]
        assert (len(lines), pool.stats()["runs"]["total"]) == (1, 1)


@pytest.mark.parametrize(
    ("name", "status", "code"),
    [("mock.broken", 502, "upstream_error"), ("mock.never", 504, "deadline_exceeded")],
)
async def test_stream_reports_a_failed_run(mock_site, settings, name, status, code):
    async with serving(mock_site, settings()) as (client, _):
        control = await client.get(f"/v1/run/{name}")
        assert control.json()["error"]["code"] == code  # control: /v1/run says why
        resp = await client.get(f"/v1/stream/{name}")
        assert resp.status_code == status, f"{resp.status_code} body={resp.text!r}"
        assert resp.json()["error"]["code"] == code


async def test_stream_rejects_a_missing_parameter(mock_site, settings):
    async with serving(mock_site, settings()) as (client, _):
        resp = await client.get("/v1/stream/mock.needs")
        assert resp.status_code == 400
        assert resp.json()["error"]["code"] == "invalid_params"


async def test_stream_runs_a_profile_recipe_in_its_profile(mock_site, settings, tmp_path):
    opened = []

    def profile_factory(directory):
        opened.append(directory.name)
        return ChromeProfileDriver(directory)

    config = settings()
    pool = Pool(config, profile_driver_factory=profile_factory)
    async with serving(mock_site, config, pool) as (client, _):
        resp = await client.get("/v1/stream/mock.gated")
        assert opened == ["demo"], f"profile opened={opened} answer={resp.status_code}"


async def test_stream_accepts_format_ndjson(mock_site, settings):
    async with serving(mock_site, settings()) as (client, _):
        resp = await client.get("/v1/stream/mock.items", params={"format": "ndjson"})
        assert resp.status_code == 200
        assert json.loads(resp.text.splitlines()[0])["data"]["items"]


async def test_stream_applies_the_hook(mock_site, settings):
    async with serving(mock_site, settings()) as (client, _):
        assert (await client.get("/v1/run/mock.hooked")).json()["data"] == "redacted"
        resp = await client.get("/v1/stream/mock.hooked")
        assert '"redacted"' in resp.text, resp.text[:200]


async def test_stream_uses_the_configured_browser(mock_site, settings, monkeypatch):
    chosen = []

    async def record_start(self):
        chosen.append(type(self).__name__)
        raise BrowserNotInstalled("test browser", "not really launched")

    monkeypatch.setattr(ChromeDriver, "start", record_start)
    config = settings(browser="chromium")
    loaded = LoadedRecipes()
    loaded.recipes = {r.name: r for r in recipes_for(mock_site)}
    # No lifespan: the pool must not warm a browser before the request.
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(config, loaded)),
        base_url=BASE,
        headers=AUTH,
    )
    async with client:
        resp = await client.get("/v1/stream/mock.items")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "browser_not_installed"
    assert chosen == ["ChromiumDriver"]


NDJSON = {"format": "ndjson"}


async def test_collect_all_streams_one_line_per_item(mock_site, settings):
    async with serving(mock_site, settings()) as (client, _):
        resp = await client.get("/v1/stream/mock.dual", params=NDJSON)
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("application/x-ndjson")
        items = lines_of(resp)
        assert [item["meta"]["seq"] for item in items] == [1, 2]
        assert sorted(key for item in items for key in item["data"]["data"]) == ["first", "second"]
        assert {item["meta"]["matched_url"].split("/", 3)[3] for item in items} == {"api/dual?n=*"}


async def test_a_failure_after_the_first_item_ends_the_stream_with_an_error_line(
    mock_site, settings, caplog
):
    async with serving(mock_site, settings()) as (client, _):
        with caplog.at_level(logging.INFO, logger="api_everything.runs"):
            resp = await client.get("/v1/stream/mock.cut", params=NDJSON)
        assert resp.status_code == 200  # already sent when the deadline passed
        *items, last = lines_of(resp)
        assert [item["meta"]["seq"] for item in items] == [1, 2]
        assert last["error"]["code"] == "deadline_exceeded"
        (logged,) = [json.loads(r.message) for r in caplog.records]
        assert (logged["outcome"], logged["count"]) == ("deadline_exceeded", 2)


async def test_items_arrive_live_and_leaving_frees_the_browser_slot(mock_site, settings, caplog):
    """A real socket: only there can a client hang up in the middle of a stream."""
    config = settings(pool=PoolConfig(none_size=1, queue_depth=0))
    loaded = LoadedRecipes()
    loaded.recipes = {r.name: r for r in recipes_for(mock_site)}
    pool = Pool(config)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(create_app(config, loaded, pool=pool), port=port, log_level="warning")
    )
    serving_task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            await asyncio.sleep(0.05)

        def running() -> int:
            return pool.stats()["lanes"]["none"]["running"]

        with caplog.at_level(logging.INFO, logger="api_everything.runs"):
            base = f"http://127.0.0.1:{port}"
            async with httpx.AsyncClient(base_url=base, headers=AUTH, timeout=30) as client:
                async with client.stream("GET", "/v1/stream/mock.slow", params=NDJSON) as resp:
                    first = json.loads(await anext(resp.aiter_lines()))
                    assert first["meta"]["seq"] == 1
                    assert running() == 1  # the item came while the run was still working
            async with asyncio.timeout(5):  # the run itself has 10 more seconds to go
                while running():
                    await asyncio.sleep(0.05)
        outcomes = [
            json.loads(r.message)["outcome"]
            for r in caplog.records
            if r.name == "api_everything.runs"
        ]
        assert outcomes == ["client_disconnected"]
    finally:
        server.should_exit = True
        await serving_task


@pytest.mark.parametrize(
    ("name", "params", "code"),
    [
        ("mock.listhook", {}, "not_streamable"),
        ("mock.items", {"format": "xml"}, "invalid_params"),
    ],
)
async def test_stream_refuses_before_running_anything(mock_site, settings, name, params, code):
    async with serving(mock_site, settings()) as (client, pool):
        resp = await client.get(f"/v1/stream/{name}", params=params)
        assert (resp.status_code, resp.json()["error"]["code"]) == (400, code)
        assert pool.stats()["runs"]["total"] == 0


async def test_stream_refuses_a_profile_recipe_without_a_token(mock_site, settings):
    async with serving(mock_site, settings(token=None)) as (client, pool):
        resp = await client.get("/v1/stream/mock.gated")
        assert (resp.status_code, resp.json()["error"]["code"]) == (403, "token_required")
        assert pool.stats()["runs"]["total"] == 0
