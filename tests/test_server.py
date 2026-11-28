"""The HTTP surface, tested against a stub pool so every rule is exercised without a browser."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from api_everything.config import Config
from api_everything.engine import RunResult
from api_everything.errors import RunError
from api_everything.recipe import Recipe
from api_everything.recipe.loader import LoadedRecipes
from api_everything.server import create_app

pytestmark = pytest.mark.timeout(30)

TOKEN = "s3cret-token"
BASE = "http://127.0.0.1:8787"


def recipe(
    name="shop.search", session="none", hook=None, params=None, eval_=False, cache_ttl=0
) -> Recipe:
    url = "https://example.com/s" + ("?q={{q}}" if params else "")
    data = {
        "schema_version": 1,
        "name": name,
        "description": f"the {name} recipe",
        "session": session,
        "url": url,
        "matcher": {"url_regex": "/api"},
        "cache_ttl": cache_ttl,
        "check": {"params": {"q": "x"} if params else {}, "expect": [{"path": "$.x"}]},
    }
    if params:
        data["params"] = {"q": {"type": "string"}}
    if hook:
        data["hook"] = hook
    if eval_:
        data["actions"] = [{"action": "eval", "script": "1"}]
    return Recipe.model_validate(data)


class StubPool:
    """Stands in for the real pool: records what the server asks of it."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.started = self.stopped = False
        self.to_raise: BaseException | None = None
        self.data = {"hello": "world"}

    async def start(self) -> None:
        self.started = True

    async def stop(self) -> None:
        self.stopped = True

    async def run(self, recipe, params=None, *, deadline_seconds=None, hook=None):
        self.calls.append(
            {"recipe": recipe.name, "params": params, "deadline": deadline_seconds, "hook": hook}
        )
        if self.to_raise is not None:
            raise self.to_raise
        return RunResult(
            data=self.data,
            meta={"recipe": recipe.name, "status": 200, "count": 1, "duration_ms": 12},
        )

    def stats(self):
        return {"lanes": {}, "runs": {"total": 0, "by_outcome": {}}, "latency_ms": {}}


def build(recipes=None, *, token=None, hooks_dir=None, docs=False, ui=False):
    loaded = LoadedRecipes()
    for r in recipes or [recipe()]:
        loaded.recipes[r.name] = r
    config = Config(token=SecretStr(token) if token else None, hooks_dir=hooks_dir)
    pool = StubPool()
    app = create_app(config, loaded, pool=pool, docs=docs, ui=ui)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)
    return client, pool, app


AUTH = {"Authorization": f"Bearer {TOKEN}"}


# --- the envelope -----------------------------------------------------------------------


async def test_a_run_answers_with_data_and_meta():
    client, pool, _ = build()
    resp = await client.get("/v1/run/shop.search")
    assert resp.status_code == 200
    assert resp.json() == {
        "data": {"hello": "world"},
        "meta": {"recipe": "shop.search", "status": 200, "count": 1, "duration_ms": 12},
    }
    assert pool.calls[0]["params"] == {} and pool.calls[0]["deadline"] is None


async def test_a_missing_browser_is_a_503_with_the_fix_and_no_retry_after_header():
    client, pool, _ = build()
    pool.to_raise = RunError(
        "browser_not_installed", "not installed. Run `install-it` once.", http_status=503
    )
    resp = await client.get("/v1/run/shop.search")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "browser_not_installed"
    assert "install-it" in resp.json()["error"]["message"]
    assert "retry-after" not in resp.headers  # waiting cannot install a browser


async def test_errors_use_the_same_envelope_with_status_and_retry_after():
    client, pool, _ = build()
    pool.to_raise = RunError("queue_full", "too busy", http_status=429, meta={"retry_after": 3})
    resp = await client.get("/v1/run/shop.search")
    assert resp.status_code == 429
    assert resp.json() == {
        "error": {"code": "queue_full", "message": "too busy"},
        "meta": {"retry_after": 3},
    }
    assert resp.headers["retry-after"] == "3"


async def test_an_unexpected_failure_is_a_500_without_details():
    client, pool, _ = build()
    pool.to_raise = KeyError("secret-detail")
    resp = await client.get("/v1/run/shop.search")
    assert resp.status_code == 500
    assert resp.json()["error"]["code"] == "internal_error"
    assert "secret-detail" not in resp.text and "KeyError" in resp.text  # type only


async def test_an_unknown_recipe_is_a_404():
    client, _, _ = build()
    resp = await client.get("/v1/run/nope.nothing")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "recipe_not_found"


# --- parameters -------------------------------------------------------------------------


async def test_params_come_from_the_query_string_or_a_json_body():
    client, pool, _ = build([recipe(params=True)])
    await client.get("/v1/run/shop.search", params={"q": "from query"})
    await client.post("/v1/run/shop.search", json={"q": "from body"})
    assert [c["params"] for c in pool.calls] == [{"q": "from query"}, {"q": "from body"}]


@pytest.mark.parametrize(
    ("kwargs", "fragment"),
    [
        ({"params": [("q", "a"), ("q", "b")]}, "more than once"),
        (
            {"content": b"{not json", "headers": {"content-type": "application/json"}},
            "not valid JSON",
        ),
        ({"json": ["a", "list"]}, "must be a JSON object"),
        ({"json": {"q": {"nested": 1}}}, "string, number or boolean"),
        ({"json": {"q": "x"}, "params": {"q": "y"}}, "both the query string and the body"),
    ],
)
async def test_bad_params_are_400_with_a_clear_message(kwargs, fragment):
    client, pool, _ = build([recipe(params=True)])
    resp = await client.post("/v1/run/shop.search", **kwargs)
    assert resp.status_code == 400, resp.text
    assert resp.json()["error"]["code"] == "invalid_params"
    assert fragment in resp.json()["error"]["message"]
    assert pool.calls == []  # never reached the pool


async def test_a_post_must_be_json_and_not_huge():
    client, pool, _ = build([recipe(params=True)])
    plain = await client.post(
        "/v1/run/shop.search", content=b"q=x", headers={"content-type": "text/plain"}
    )
    assert plain.status_code == 415
    assert plain.json()["error"]["code"] == "unsupported_media_type"
    form = await client.post("/v1/run/shop.search", data={"q": "x"})  # urlencoded form
    assert form.status_code == 415
    big = await client.post("/v1/run/shop.search", json={"q": "x" * 70_000})
    assert big.status_code == 413
    assert pool.calls == []


async def test_an_empty_post_body_is_allowed():
    client, pool, _ = build()
    resp = await client.post("/v1/run/shop.search", headers={"content-type": "application/json"})
    assert resp.status_code == 200 and pool.calls[0]["params"] == {}


async def test_the_callers_deadline_header_is_forwarded_or_rejected():
    client, pool, _ = build()
    await client.get("/v1/run/shop.search", headers={"X-Deadline-Seconds": "2.5"})
    assert pool.calls[0]["deadline"] == 2.5
    for bad in ("abc", "0", "-3", "nan", "inf"):
        resp = await client.get("/v1/run/shop.search", headers={"X-Deadline-Seconds": bad})
        assert resp.status_code == 400, bad
        assert resp.json()["error"]["code"] == "invalid_params"


# --- who may call -----------------------------------------------------------------------


async def test_with_a_token_every_request_but_healthz_needs_it():
    client, pool, _ = build(token=TOKEN)
    assert (await client.get("/healthz")).status_code == 200  # open, reveals nothing
    for path in ("/v1/run/shop.search", "/v1/recipes", "/v1/stats"):
        missing = await client.get(path)
        assert missing.status_code == 401
        assert missing.headers["www-authenticate"] == "Bearer"
        assert missing.json()["error"]["code"] == "unauthorized"
        wrong = await client.get(path, headers={"Authorization": "Bearer nope"})
        assert wrong.status_code == 401
        basic = await client.get(path, headers={"Authorization": f"Basic {TOKEN}"})
        assert basic.status_code == 401
    assert pool.calls == []
    assert (await client.get("/v1/run/shop.search", headers=AUTH)).status_code == 200


async def test_without_a_token_only_loopback_host_names_are_served():
    client, _, _ = build()
    for host in ("localhost:8787", "127.0.0.1:8787", "127.0.0.1", "[::1]:8787", "LOCALHOST"):
        resp = await client.get("/v1/recipes", headers={"Host": host})
        assert resp.status_code == 200, host
    for host in ("evil.example.com", "evil.example.com:8787", "192.168.1.5:8787", "attacker.test"):
        resp = await client.get("/v1/run/shop.search", headers={"Host": host})
        assert resp.status_code == 403, host
        assert resp.json()["error"]["code"] == "bad_host"


async def test_healthz_ignores_the_host_check():
    client, _, _ = build()
    assert (await client.get("/healthz", headers={"Host": "anything.test"})).status_code == 200


async def test_a_profile_recipe_is_refused_without_a_token_even_on_loopback():
    client, pool, _ = build([recipe(session="profile:quora")])
    resp = await client.get("/v1/run/shop.search")
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "token_required"
    assert pool.calls == []


async def test_a_profile_recipe_runs_with_the_token():
    client, pool, _ = build([recipe(session="profile:quora")], token=TOKEN)
    assert (await client.get("/v1/run/shop.search", headers=AUTH)).status_code == 200
    assert pool.calls[0]["recipe"] == "shop.search"


async def test_no_cors_headers_are_ever_sent():
    client, _, _ = build()
    resp = await client.get("/v1/recipes", headers={"Origin": "https://evil.example"})
    assert not any(h.lower().startswith("access-control-") for h in resp.headers)
    preflight = await client.options(
        "/v1/run/shop.search",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert not any(h.lower().startswith("access-control-") for h in preflight.headers)


async def test_no_api_docs_are_exposed():
    client, _, _ = build()
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert (await client.get(path)).status_code == 404


async def test_api_docs_are_exposed_when_opted_in():
    client, _, _ = build(docs=True)
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert (await client.get(path)).status_code == 200
    spec = (await client.get("/openapi.json")).json()
    assert spec["info"]["title"] == "Api-everything"
    assert "/v1/run/{name}" not in spec["paths"]
    assert "/v1/run/shop.search" in spec["paths"]
    assert "RunMeta" in spec["components"]["schemas"]


async def test_no_ui_is_exposed_by_default():
    client, _, _ = build()
    assert (await client.get("/ui")).status_code == 404
    assert (
        await client.post("/v1/ui/probe", json={"url": "https://example.com"})
    ).status_code == 404
    assert (
        await client.post("/v1/ui/scaffold", json={"name": "a.b", "url": "https://x.io"})
    ).status_code == 404


async def test_reload_endpoint_refreshes_recipes():
    client, _, _ = build()
    res = await client.post("/v1/reload")
    assert res.status_code == 200
    assert res.json()["status"] == "reloaded"


async def test_ui_is_exposed_when_opted_in():
    client, _, _ = build(ui=True)
    res = await client.get("/ui")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert "Api-everything Playground" in res.text


@pytest.mark.parametrize(
    "url", [r"https://evil.example\@shop.example.com/x", "https://user@host.example/"]
)
async def test_ui_probe_and_scaffold_refuse_disguised_hosts(url, tmp_path: Path, monkeypatch):
    def never(*args, **kwargs):
        raise AssertionError("a disguised URL must be refused before it is used")

    monkeypatch.setattr("api_everything.server.probe_target", never)
    monkeypatch.setattr("api_everything.server.scaffold_recipe", never)
    app = create_app(Config(recipes_dir=tmp_path), LoadedRecipes(), pool=StubPool(), ui=True)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)
    for path, body in [("probe", {"url": url}), ("scaffold", {"name": "a.b", "url": url})]:
        res = await client.post(f"/v1/ui/{path}", json=body)
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "invalid_params"


async def test_ui_shell_accessible_with_token_while_api_stays_protected():
    client, _, _ = build(token=TOKEN, ui=True)
    assert (await client.get("/ui")).status_code == 200
    assert (await client.get("/v1/recipes")).status_code == 401
    assert (await client.get("/metrics")).status_code == 401
    assert (await client.get("/v1/recipes", headers=AUTH)).status_code == 200


async def test_recipe_cache_ttl_hits_and_bypasses():
    r = recipe(params=True, cache_ttl=60)
    client, pool, _ = build(recipes=[r])

    first = await client.get("/v1/run/shop.search?q=hello")
    assert first.status_code == 200
    assert first.json()["meta"].get("cached") is None
    assert len(pool.calls) == 1

    # Second call with same params hits cache without calling pool.run.
    second = await client.get("/v1/run/shop.search?q=hello")
    assert second.status_code == 200
    assert second.json()["meta"]["cached"] is True
    assert second.json()["data"] == first.json()["data"]
    assert len(pool.calls) == 1

    # Different params miss cache.
    other = await client.get("/v1/run/shop.search?q=world")
    assert other.status_code == 200
    assert other.json()["meta"].get("cached") is None
    assert len(pool.calls) == 2

    # Cache-Control: no-cache bypasses cache and runs pool again.
    refreshed = await client.get(
        "/v1/run/shop.search?q=hello", headers={"Cache-Control": "no-cache"}
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["meta"].get("cached") is None
    assert len(pool.calls) == 3


async def test_cache_does_not_bypass_profile_token_check():
    r = recipe(session="profile:work", params=True, cache_ttl=60)
    client, pool, _ = build(recipes=[r], token=TOKEN)
    assert (await client.get("/v1/run/shop.search?q=hello")).status_code == 401
    assert (await client.get("/v1/run/shop.search?q=hello", headers=AUTH)).status_code == 200
    assert len(pool.calls) == 1
    assert (await client.get("/v1/run/shop.search?q=hello", headers=AUTH)).json()["meta"][
        "cached"
    ] is True
    assert len(pool.calls) == 1


# --- recipes and stats ------------------------------------------------------------------


async def test_the_recipe_listing_shows_params_session_and_flags():
    client, _, _ = build(
        [recipe(), recipe("shop.risky", eval_=True), recipe("shop.q", params=True)]
    )
    listing = (await client.get("/v1/recipes")).json()["recipes"]
    assert [r["name"] for r in listing] == ["shop.q", "shop.risky", "shop.search"]
    by_name = {r["name"]: r for r in listing}
    assert by_name["shop.risky"]["uses_eval"] is True
    assert by_name["shop.search"]["uses_eval"] is False
    assert by_name["shop.q"]["params"]["q"] == {
        "type": "string", "required": True, "default": None, "description": "",
    }
    assert by_name["shop.search"]["session"] == "none"
    assert by_name["shop.search"]["status"] == "stable"


async def test_a_recipe_definition_is_returned_and_unknown_is_404():
    client, _, _ = build()
    one = await client.get("/v1/recipes/shop.search")
    assert one.status_code == 200 and one.json()["name"] == "shop.search"
    assert one.json()["matcher"] == {
        "url_regex": "/api",
        "accept_status": None,
        "graphql_operation": None,
        "transport": "http",
    }
    assert (await client.get("/v1/recipes/no.such")).status_code == 404


async def test_stats_need_a_token_and_include_memory():
    without, _, _ = build()
    resp = await without.get("/v1/stats")
    assert resp.status_code == 403 and resp.json()["error"]["code"] == "token_required"

    client, _, _ = build(token=TOKEN)
    stats = (await client.get("/v1/stats", headers=AUTH)).json()
    assert {"lanes", "runs", "latency_ms", "process", "version", "uptime_seconds"} <= set(stats)
    assert stats["process"]["daemon_rss_mb"] > 0
    assert stats["process"]["children_rss_mb"] >= 0


# --- hooks, lifecycle, logs -------------------------------------------------------------


async def test_a_recipes_hook_is_loaded_at_startup_and_passed_to_the_pool(tmp_path: Path):
    (tmp_path / "shout.py").write_text("def transform(data, params):\n    return data\n")
    client, pool, _ = build([recipe(hook="shout")], hooks_dir=tmp_path)
    await client.get("/v1/run/shop.search")
    assert callable(pool.calls[0]["hook"])


async def test_the_pool_is_started_and_stopped_with_the_app():
    _, pool, app = build()
    async with app.router.lifespan_context(app):
        assert pool.started and not pool.stopped
    assert pool.stopped


async def test_every_run_logs_one_metadata_only_line(caplog):
    client, pool, _ = build([recipe(params=True)])
    with caplog.at_level(logging.INFO, logger="api_everything.runs"):
        await client.get("/v1/run/shop.search", params={"q": "my private search"})
        pool.to_raise = RunError("rate_limited", "slow down", http_status=429)
        await client.get("/v1/run/shop.search", params={"q": "my private search"})
    lines = [json.loads(r.getMessage()) for r in caplog.records]
    assert [(x["outcome"], x["http_status"]) for x in lines] == [("ok", 200), ("rate_limited", 429)]
    assert lines[0]["params_hash"] == lines[1]["params_hash"]  # same request, same fingerprint
    assert all("private" not in r.getMessage() for r in caplog.records)
    assert lines[0]["site_status"] == 200 and lines[0]["count"] == 1
