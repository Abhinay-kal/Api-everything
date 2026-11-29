"""The MCP bridge: an agent's view of the daemon, tested against real `create_app` daemons."""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
import yaml
from mcp import Client, StdioServerParameters
from pydantic import SecretStr

from api_everything import cli, mcp_bridge
from api_everything.config import Config, RateLimitConfig
from api_everything.engine import RunResult
from api_everything.errors import RunError
from api_everything.mcp_bridge import (
    NO_MATCH_TOOL,
    NOT_RUNNING_TOOL,
    Bridge,
    Exposure,
    input_schema,
    site_of,
    tool_name,
)
from api_everything.mock_site.app import ITEMS
from api_everything.pool import Pool
from api_everything.recipe import Recipe
from api_everything.recipe.loader import LoadedRecipes, bundled_recipes_dir, load_recipes
from api_everything.server import create_app

BASE = "http://127.0.0.1:8750"
TOKEN = "bridge-token"
FAST = RateLimitConfig(rate_per_second=100_000, burst=100_000, max_wait_seconds=0)


def make(
    name, *, session="none", status="stable", params=None, description=None, eval_=False
) -> Recipe:
    query = "&".join(f"{p}={{{{{p}}}}}" for p in (params or {}))
    data = {
        "schema_version": 1,
        "name": name,
        "status": status,
        "session": session,
        "description": description or f"the {name} recipe",
        "url": "https://example.com/s" + (f"?{query}" if query else ""),
        "matcher": {"url_regex": "/api"},
        "params": params or {},
        "check": {
            "params": {
                name: "1" if spec.get("type") == "integer" else "x"
                for name, spec in (params or {}).items()
                if spec.get("required", True)
            },
            "expect": [{"path": "$.x"}],
        },
    }
    if eval_:
        data["actions"] = [{"action": "eval", "script": "1"}]
    return Recipe.model_validate(data)


class StubPool:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.to_raise: BaseException | None = None

    async def start(self) -> None: ...
    async def stop(self) -> None: ...

    async def run(self, recipe, params=None, *, deadline_seconds=None, hook=None):
        self.calls.append((recipe.name, dict(params or {})))
        if self.to_raise is not None:
            raise self.to_raise
        meta = {"recipe": recipe.name, "count": 1}
        return RunResult(data={"echo": dict(params or {})}, meta=meta)

    def stats(self):
        return {}


RECIPES = [
    make(
        "shop.search",
        params={
            "q": {"type": "string", "required": True, "description": "what to search for"},
            "limit": {"type": "integer", "required": False, "default": 5},
        },
        description="Search the shop.",
    ),
    make("blog.latest", description="Latest posts."),
    make("flaky.thing", status="experimental"),
    make("acct.inbox", session="profile:acct"),
    make("calc.run", eval_=True),
]


def daemon(token=None):
    loaded = LoadedRecipes()
    loaded.recipes = {r.name: r for r in RECIPES}
    pool = StubPool()
    config = Config(token=SecretStr(token) if token else None, rate_limit=FAST)
    app = create_app(config, loaded, pool=pool)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE), pool


def bridge_for(client, *, token=None, exposure=None) -> Bridge:
    return Bridge(BASE, token=token, exposure=exposure, client=client)


async def text_of(result) -> str:
    return "\n".join(block.text for block in result.content)


# --- what the agent is offered ------------------------------------------------------------


async def test_by_default_only_stable_recipes_that_need_no_login_are_offered():
    client, _ = daemon()
    async with Client(bridge_for(client).server()) as agent:
        names = sorted(t.name for t in (await agent.list_tools()).tools)
    assert names == ["blog_latest", "calc_run", "shop_search"]  # not flaky, not acct_inbox


@pytest.mark.parametrize(
    ("exposure", "extra"),
    [
        (Exposure(include_experimental=True), {"flaky_thing"}),
        (Exposure(include_profiles=True), {"acct_inbox"}),
        (Exposure(True, True), {"flaky_thing", "acct_inbox"}),
    ],
)
async def test_experimental_and_logged_in_recipes_are_opt_in(exposure, extra):
    client, _ = daemon()
    async with Client(bridge_for(client, exposure=exposure).server()) as agent:
        names = {t.name for t in (await agent.list_tools()).tools}
    assert names == {"blog_latest", "calc_run", "shop_search"} | extra


async def test_each_recipe_is_a_typed_read_only_tool_with_its_description():
    client, _ = daemon()
    async with Client(bridge_for(client, exposure=Exposure(True, True)).server()) as agent:
        tools = {t.name: t for t in (await agent.list_tools()).tools}
    search = tools["shop_search"]
    assert search.description.startswith("Search the shop.")
    assert search.input_schema == {
        "type": "object",
        "properties": {
            "q": {"type": "string", "description": "what to search for"},
            "limit": {"type": "integer", "default": 5},
        },
        "required": ["q"],
        "additionalProperties": False,
    }
    assert search.annotations.read_only_hint is True and search.annotations.open_world_hint
    assert "EXPERIMENTAL" in tools["flaky_thing"].description
    assert "logged-in account" in tools["acct_inbox"].description
    assert "logged-in" not in search.description
    # A logged-in or custom-JavaScript recipe can act as the user, so it never claims read-only.
    assert tools["acct_inbox"].annotations.read_only_hint is None
    assert tools["calc_run"].annotations.read_only_hint is None


def test_tool_names_are_valid_and_a_recipe_with_no_params_has_an_empty_schema():
    assert tool_name("reddit.search") == "reddit_search"
    assert input_schema({"params": {}}) == {
        "type": "object", "properties": {}, "additionalProperties": False,
    }


# --- choosing sites -----------------------------------------------------------------------


def only(*sites, **flags) -> Exposure:
    return Exposure(sites=frozenset(sites), **flags)


async def listed(client, exposure) -> list:
    async with Client(bridge_for(client, exposure=exposure).server()) as agent:
        return (await agent.list_tools()).tools


async def test_sites_narrows_the_tools_to_the_named_sites():
    client, _ = daemon()
    names = sorted(t.name for t in await listed(client, only("shop", "blog")))
    assert names == ["blog_latest", "shop_search"]


async def test_a_left_out_site_cannot_be_called_by_guessing_its_tool_name():
    client, pool = daemon()
    async with Client(bridge_for(client, exposure=only("shop")).server()) as agent:
        result = await agent.call_tool("blog_latest", {})
        assert result.is_error and "unknown tool" in await text_of(result)
    assert pool.calls == []


async def test_naming_a_site_never_unhides_experimental_or_logged_in_recipes():
    client, pool = daemon()
    async with Client(bridge_for(client, exposure=only("shop", "flaky", "acct")).server()) as agent:
        assert [t.name for t in (await agent.list_tools()).tools] == ["shop_search"]
        for hidden in ("flaky_thing", "acct_inbox"):
            assert (await agent.call_tool(hidden, {})).is_error
    assert pool.calls == []
    opted_in = await listed(client, only("flaky", include_experimental=True))
    assert [t.name for t in opted_in] == ["flaky_thing"]


async def test_a_mistyped_site_is_explained_to_the_agent_and_said_once_on_stderr(capsys):
    client, pool = daemon()
    async with Client(bridge_for(client, exposure=only("shopp")).server()) as agent:
        (placeholder,) = (await agent.list_tools(cache_mode="refresh")).tools
        await agent.list_tools(cache_mode="refresh")
        assert placeholder.name == NO_MATCH_TOOL
        assert "no site named shopp" in placeholder.description
        result = await agent.call_tool(NO_MATCH_TOOL, {})
        assert result.is_error and "no site named shopp" in await text_of(result)
    captured = capsys.readouterr()
    assert captured.err.count("no site named shopp") == 1
    assert captured.out == ""  # stdout belongs to the protocol
    assert pool.calls == []


async def test_a_site_with_only_hidden_recipes_says_which_flag_it_needs():
    client, _ = daemon()
    (placeholder,) = await listed(client, only("flaky"))
    assert placeholder.name == NO_MATCH_TOOL
    assert "--include-experimental" in placeholder.description


async def test_one_wrong_name_among_good_ones_is_reported_and_the_rest_still_work(capsys):
    client, _ = daemon()
    assert [t.name for t in await listed(client, only("shop", "shopp"))] == ["shop_search"]
    assert "no site named shopp" in capsys.readouterr().err


def run_mcp_command(monkeypatch, tmp_path, *args) -> tuple[int, list[Bridge]]:
    started: list[Bridge] = []

    async def fake_serve(bridge):
        started.append(bridge)
        await bridge.aclose()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(mcp_bridge, "serve_stdio", fake_serve)
    return cli.main(["mcp", *args]), started


def test_the_sites_flag_accepts_commas_repeats_spaces_and_capitals(monkeypatch, tmp_path):
    code, (bridge,) = run_mcp_command(
        monkeypatch, tmp_path, "--sites", " Shop, blog,,", "--sites", "calc"
    )
    assert code == 0
    assert bridge._exposure.sites == {"shop", "blog", "calc"}


def test_without_the_sites_flag_every_site_is_offered(monkeypatch, tmp_path):
    code, (bridge,) = run_mcp_command(monkeypatch, tmp_path)
    assert code == 0 and bridge._exposure.sites is None


def test_an_empty_sites_list_is_refused_instead_of_offering_everything(
    monkeypatch, tmp_path, capsys
):
    code, started = run_mcp_command(monkeypatch, tmp_path, "--sites", " , ")
    assert code == 2 and started == []
    assert "at least one site" in capsys.readouterr().err


def test_the_starter_list_in_every_launch_file_names_real_sites_with_tools():
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "server.json").read_text())
    (in_manifest,) = [
        a["default"] for a in manifest["packages"][0]["packageArguments"] if a.get("name")
    ]
    lists = {"server.json": in_manifest}
    for name in ("cursor_mcp.json", "windsurf_mcp.json"):
        config = json.loads((root / "examples" / name).read_text())
        args = config["mcpServers"]["api-everything"]["args"]
        lists[name] = args[args.index("--sites") + 1]
    smithery = yaml.safe_load((root / "smithery.yaml").read_text())
    lists["smithery.yaml"] = smithery["startCommand"]["configSchema"]["properties"]["sites"][
        "default"
    ]
    claude = (root / "examples" / "claude_code.md").read_text()
    lists["claude_code.md"] = re.search(r"mcp --sites (\S+)", claude).group(1)
    readme = (root / "README.md").read_text()
    lists["README.md"] = re.search(r"start with\n`([a-z0-9_,-]+)`", readme)[1]

    assert len(set(lists.values())) == 1, lists
    recipes = load_recipes(bundled_recipes_dir()).recipes.values()
    offered = {site_of(r.name) for r in recipes if r.status == "stable" and r.session == "none"}
    assert set(in_manifest.split(",")) <= offered


# --- calling a tool -----------------------------------------------------------------------


async def test_a_call_runs_the_recipe_on_the_daemon_and_returns_its_json_with_meta():
    client, pool = daemon()
    async with Client(bridge_for(client).server()) as agent:
        result = await agent.call_tool("shop_search", {"q": "shoes", "limit": 3})
    assert not result.is_error
    assert pool.calls == [("shop.search", {"q": "shoes", "limit": 3})]
    data_block, meta_block = result.content
    assert json.loads(data_block.text) == {"echo": {"q": "shoes", "limit": 3}}
    assert meta_block.text.startswith("meta: ") and '"recipe":"shop.search"' in meta_block.text


async def test_missing_values_are_not_sent_so_the_daemon_applies_its_own_defaults():
    client, pool = daemon()
    async with Client(bridge_for(client).server()) as agent:
        await agent.call_tool("shop_search", {"q": "x", "limit": None})
    assert pool.calls == [("shop.search", {"q": "x"})]


async def test_the_daemons_errors_reach_the_agent_with_their_code_and_wait_time():
    client, pool = daemon()
    async with Client(bridge_for(client).server()) as agent:
        pool.to_raise = RunError(
            "queue_full", "too busy", http_status=429, meta={"retry_after": 3}
        )
        busy = await agent.call_tool("blog_latest", {})
        assert busy.is_error
        assert await text_of(busy) == "queue_full: too busy (retry after 3s)"

        pool.to_raise = RunError("invalid_params", "q is required", http_status=400)
        bad = await agent.call_tool("shop_search", {})
        assert bad.is_error and await text_of(bad) == "invalid_params: q is required"


async def test_a_hidden_recipe_cannot_be_called_by_guessing_its_tool_name():
    client, pool = daemon()
    async with Client(bridge_for(client).server()) as agent:
        for hidden in ("flaky_thing", "acct_inbox", "nope"):
            result = await agent.call_tool(hidden, {})
            assert result.is_error and "unknown tool" in await text_of(result)
    assert pool.calls == []  # nothing reached the daemon's pool


async def test_the_daemons_token_is_sent_and_a_missing_one_is_explained():
    client, pool = daemon(token=TOKEN)
    async with Client(bridge_for(client, token=TOKEN).server()) as agent:
        assert (await agent.call_tool("blog_latest", {})).is_error is False

    async with Client(bridge_for(client).server()) as agent:  # no token given
        listed = (await agent.list_tools()).tools
        assert [t.name for t in listed] == [NOT_RUNNING_TOOL]
        assert "API_EVERYTHING_TOKEN" in listed[0].description
        refused = await agent.call_tool("blog_latest", {})
        assert refused.is_error and "API_EVERYTHING_TOKEN" in await text_of(refused)


# --- no daemon ----------------------------------------------------------------------------


def unused_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def test_without_a_daemon_the_bridge_still_starts_and_says_how_to_start_one():
    bridge = Bridge(f"http://127.0.0.1:{unused_port()}")
    async with Client(bridge.server()) as agent:
        (only,) = (await agent.list_tools()).tools
        assert only.name == NOT_RUNNING_TOOL
        assert "api-everything serve" in only.description
        result = await agent.call_tool("shop_search", {"q": "x"})
        assert result.is_error and "api-everything serve" in await text_of(result)


async def test_the_tools_appear_once_the_daemon_does_without_restarting_the_bridge():
    client, _ = daemon()

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("nothing is listening")

    down = httpx.AsyncClient(transport=httpx.MockTransport(refuse))
    bridge = Bridge(BASE, client=down)
    async with Client(bridge.server()) as agent:
        assert [t.name for t in (await agent.list_tools(cache_mode="refresh")).tools] == [
            NOT_RUNNING_TOOL
        ]
        bridge._client = client  # the daemon was started
        names = {t.name for t in (await agent.list_tools(cache_mode="refresh")).tools}
        assert names == {"blog_latest", "calc_run", "shop_search"}


async def test_a_call_after_the_daemon_starts_tells_a_listening_client_the_tools_changed():
    from mcp.client.subscriptions import ToolsListChanged

    client, _ = daemon()

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("nothing is listening")

    bridge = Bridge(BASE, client=httpx.AsyncClient(transport=httpx.MockTransport(refuse)))
    async with Client(bridge.server()) as agent:
        assert [t.name for t in (await agent.list_tools()).tools] == [NOT_RUNNING_TOOL]
        async with agent.listen(tools_list_changed=True) as events:
            down = await agent.call_tool(NOT_RUNNING_TOOL, {})  # still down: nothing to announce
            assert down.is_error and "api-everything serve" in await text_of(down)
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(anext(events), 0.3)

            bridge._client = client  # the daemon was started after the agent connected
            stale = await agent.call_tool(NOT_RUNNING_TOOL, {})
            assert stale.is_error and "refresh" in await text_of(stale)
            assert isinstance(await asyncio.wait_for(anext(events), 5), ToolsListChanged)

            await agent.call_tool("blog_latest", {})  # a normal call does not nag the client
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(anext(events), 0.3)

        names = {t.name for t in (await agent.list_tools()).tools}  # and listing again works
        assert names == {"blog_latest", "calc_run", "shop_search"}


def test_the_bridge_advertises_that_its_tool_list_can_change():
    bridge = Bridge(BASE)
    options = bridge.options(bridge.server())
    assert options.capabilities.tools.list_changed is True


# --- the real thing: a stdio subprocess against a daemon with real Chrome -----------------


@pytest.fixture
def live_daemon(mock_site):
    """A real daemon (uvicorn, real pool, real Chrome) on a free port, serving the mock site."""
    config = Config(token=SecretStr(TOKEN), rate_limit=FAST)
    items = Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "mock.items",
            "description": "The mock site's items.",
            "params": {"q": {"required": False, "default": "", "description": "filter"}},
            "url": f"{mock_site}/page#/api/items?q={{{{q}}}}",
            "matcher": {"url_regex": r"/api/items"},
            "check": {"params": {"q": "Item"}, "expect": [{"path": "$.items", "non_empty": True}]},
        }
    )
    loaded = LoadedRecipes()
    loaded.recipes = {"mock.items": items}
    port = unused_port()
    app = create_app(config, loaded, pool=Pool(config))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        server.should_exit = True
        if os.environ.get("CI"):
            raise RuntimeError("the daemon did not start (is Chrome installed?)")
        pytest.skip("the daemon did not start (is Chrome installed?)")
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=15)


async def test_an_agent_calls_a_recipe_over_real_stdio_through_a_real_daemon(live_daemon):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "api_everything", "mcp", "--url", live_daemon, "--sites", "mock"],
        env={**os.environ, "API_EVERYTHING_TOKEN": TOKEN},
    )
    async with Client(params) as agent:
        tools = (await agent.list_tools()).tools
        assert [t.name for t in tools] == ["mock_items"]
        result = await agent.call_tool("mock_items", {"q": "item 2"})
        # The real daemon checks values the agent sends: an undeclared parameter is its 400.
        bad = await agent.call_tool("mock_items", {"nope": "x"})
        assert bad.is_error and "invalid_params" in await text_of(bad)
    assert not result.is_error, await text_of(result)
    assert json.loads(result.content[0].text) == {"items": [ITEMS[1]]}
