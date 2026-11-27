"""Tests for the thin synchronous & asynchronous Python clients (`Client`, `AsyncClient`)."""

from __future__ import annotations

import httpx
import pytest
from pydantic import SecretStr

from api_everything import AsyncClient, Client, ClientError
from api_everything.config import Config
from api_everything.engine import RunResult
from api_everything.recipe.loader import LoadedRecipes
from api_everything.recipe.schema import Recipe
from api_everything.server import create_app

TOKEN = "s3cret-token"
BASE = "http://127.0.0.1:8787"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class _StubPool:
    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    async def run(self, recipe, params, *, deadline_seconds=None, hook=None) -> RunResult:
        return RunResult(
            data={"items": ["a", "b"]},
            meta={"recipe": recipe.name, "status": 200, "count": 2},
        )

    def stats(self) -> dict:
        return {"lanes": {}, "runs": {"total": 0, "by_outcome": {}}, "latency_ms": {}}


def _app_client(*, token: str | None = None):
    loaded = LoadedRecipes()
    r = Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "shop.search",
            "description": "Search items",
            "url": "https://example.com/s?q={{q}}",
            "params": {"q": {"type": "string"}},
            "matcher": {"url_regex": "/api"},
            "check": {"params": {"q": "x"}, "expect": [{"path": "$.x"}]},
        }
    )
    loaded.recipes[r.name] = r
    return create_app(Config(token=SecretStr(token) if token else None), loaded, pool=_StubPool())


def test_sync_client_runs_recipe_and_raises_client_error():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/healthz":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == "/v1/recipes":
            return httpx.Response(200, json={"recipes": [{"name": "shop.search"}]})
        if request.url.path == "/v1/run/shop.search":
            return httpx.Response(
                200, json={"data": {"items": ["a", "b"]}, "meta": {"status": 200}}
            )
        return httpx.Response(
            404,
            json={"error": {"code": "recipe_not_found", "message": "not found"}, "meta": {}},
        )

    transport = httpx.MockTransport(handler)
    with Client(BASE, client=httpx.Client(transport=transport, base_url=BASE)) as client:
        assert client.health() == {"status": "ok"}
        names = [r["name"] for r in client.recipes()]
        assert names == ["shop.search"]
        data = client.run("shop.search", q="playwright")
        assert data == {"items": ["a", "b"]}

        with pytest.raises(ClientError) as exc:
            client.run("missing.recipe")
        assert exc.value.code == "recipe_not_found"
        assert exc.value.http_status == 404


async def test_async_client_sends_bearer_token_and_unwraps():
    app = _app_client(token=TOKEN)
    transport = httpx.ASGITransport(app=app)
    async with AsyncClient(
        BASE, client=httpx.AsyncClient(transport=transport, base_url=BASE, headers=AUTH)
    ) as client:
        raw = await client.run_raw("shop.search", q="hello")
        assert raw["data"] == {"items": ["a", "b"]}
        assert raw["meta"]["recipe"] == "shop.search"
