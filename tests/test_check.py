"""Live checks and how they reach a running daemon."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from api_everything.check import (
    CheckSelectionError,
    check_recipes,
    daemon_base_url,
    daemon_is_running,
    daemon_runner,
    is_local,
    notify,
    select_recipes,
)
from api_everything.config import Config, ServerConfig
from api_everything.engine import RunResult
from api_everything.errors import RunError
from api_everything.recipe import Recipe
from api_everything.recipe.loader import LoadedRecipes
from api_everything.server import create_app

pytestmark = pytest.mark.timeout(30)


def make(name="shop.search", host="example.com", expect=None, params=None, status="stable"):
    data = {
        "schema_version": 1,
        "name": name,
        "status": status,
        "url": f"https://{host}/s" + ("?q={{q}}" if params else ""),
        "matcher": {"url_regex": "/api"},
        "check": {
            "params": params or {},
            "expect": expect or [{"path": "$.items", "non_empty": True}],
        },
    }
    if params:
        data["params"] = {"q": {"type": "string"}}
    return Recipe.model_validate(data)


def loaded_with(*recipes: Recipe) -> LoadedRecipes:
    loaded = LoadedRecipes()
    for recipe in recipes:
        loaded.recipes[recipe.name] = recipe
    return loaded


# --- selection --------------------------------------------------------------------------


def test_named_recipes_are_selected_in_the_order_given():
    loaded = loaded_with(make("a.one"), make("b.two"))
    chosen = select_recipes(loaded, ["b.two", "a.one"], everything=False, include_local=False)
    assert [r.name for r in chosen] == ["b.two", "a.one"]


def test_all_means_every_recipe_except_ones_pointing_at_this_machine():
    loaded = loaded_with(make("a.one"), make("mock.items", host="127.0.0.1"), make("c.three"))
    chosen = select_recipes(loaded, [], everything=True, include_local=False)
    assert [r.name for r in chosen] == ["a.one", "c.three"]
    everything = select_recipes(loaded, [], everything=True, include_local=True)
    assert [r.name for r in everything] == ["a.one", "c.three", "mock.items"]


def test_all_skips_experimental_recipes_unless_asked_but_naming_one_runs_it():
    loaded = loaded_with(make("a.stable"), make("b.blocked", status="experimental"))
    default = select_recipes(loaded, [], everything=True, include_local=False)
    assert [r.name for r in default] == ["a.stable"]
    asked = select_recipes(
        loaded, [], everything=True, include_local=False, include_experimental=True
    )
    assert [r.name for r in asked] == ["a.stable", "b.blocked"]
    named = select_recipes(loaded, ["b.blocked"], everything=False, include_local=False)
    assert [r.name for r in named] == ["b.blocked"]


def test_naming_a_local_recipe_checks_it_even_without_include_local():
    loaded = loaded_with(make("mock.items", host="localhost"))
    assert select_recipes(loaded, ["mock.items"], everything=False, include_local=False)


@pytest.mark.parametrize(
    ("names", "everything", "message"),
    [
        ([], False, "name the recipes"),
        (["a.one"], True, "not both"),
        (["no.such"], False, "unknown recipe"),
    ],
)
def test_bad_selections_say_what_is_wrong(names, everything, message):
    with pytest.raises(CheckSelectionError, match=message):
        select_recipes(
            loaded_with(make("a.one")), names, everything=everything, include_local=False
        )


def test_is_local_recognises_this_machine():
    assert is_local(make(host="127.0.0.1")) and is_local(make(host="localhost"))
    assert not is_local(make(host="example.com")) and not is_local(make(host="127.0.0.1.evil.com"))


# --- running checks ---------------------------------------------------------------------


async def test_a_check_passes_only_when_the_run_succeeds_and_every_assertion_holds():
    recipes = [
        make("a.pass"),
        make("b.wrong_shape"),
        make("c.empty"),
        make("d.error"),
    ]
    data = {
        "a.pass": {"items": [1]},
        "b.wrong_shape": {"other": 1},  # a 200 with the wrong shape
        "c.empty": {"items": []},
    }

    async def run(recipe):
        if recipe.name == "d.error":
            raise RunError("upstream_error", "the site answered 429", http_status=502)
        return RunResult(data=data[recipe.name], meta={})

    results = await check_recipes(recipes, run)
    assert [(r.recipe, r.ok) for r in results] == [
        ("a.pass", True), ("b.wrong_shape", False), ("c.empty", False), ("d.error", False),
    ]
    assert "nothing found" in results[1].detail
    assert "empty value" in results[2].detail
    assert results[3].detail.startswith("upstream_error:")
    assert results[0].detail == "ok"


async def test_every_failed_assertion_is_reported():
    recipe = make(expect=[{"path": "$.a"}, {"path": "$.b"}])

    async def run(_recipe):
        return RunResult(data={}, meta={})

    (result,) = await check_recipes([recipe], run)
    assert not result.ok and "$.a" in result.detail and "$.b" in result.detail


async def test_checks_run_one_after_another_in_order():
    order = []

    async def run(recipe):
        order.append(("start", recipe.name))
        order.append(("end", recipe.name))
        return RunResult(data={"items": [1]}, meta={})

    await check_recipes([make("a.one"), make("b.two")], run)
    assert order == [("start", "a.one"), ("end", "a.one"), ("start", "b.two"), ("end", "b.two")]


# --- reaching a daemon ------------------------------------------------------------------


class StubPool:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.to_raise: BaseException | None = None

    async def start(self) -> None: ...
    async def stop(self) -> None: ...

    async def run(self, recipe, params=None, *, deadline_seconds=None, hook=None):
        self.calls.append({"recipe": recipe.name, "params": params})
        if self.to_raise:
            raise self.to_raise
        return RunResult(data={"items": ["x"]}, meta={"recipe": recipe.name, "status": 200})

    def stats(self):
        return {}


def daemon(*, token=None):
    recipe = make(params={"q": "sample"})
    config = Config(token=SecretStr(token) if token else None)
    pool = StubPool()
    app = create_app(config, loaded_with(recipe), pool=pool)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app))
    return client, pool, recipe, "http://127.0.0.1:8787"


async def test_a_check_through_the_daemon_sends_the_sample_params_and_the_token():
    client, pool, recipe, base = daemon(token="tok")
    run = daemon_runner(client, base, "tok")
    result = await run(recipe)
    assert result.data == {"items": ["x"]}
    assert pool.calls == [{"recipe": "shop.search", "params": {"q": "sample"}}]


async def test_a_daemon_error_becomes_a_run_error_with_its_code_and_status():
    client, pool, recipe, base = daemon(token="tok")
    pool.to_raise = RunError("queue_full", "too busy", http_status=429, meta={"retry_after": 1})
    with pytest.raises(RunError) as err:
        await daemon_runner(client, base, "tok")(recipe)
    assert (err.value.code, err.value.http_status) == ("queue_full", 429)
    assert err.value.meta == {"retry_after": 1}


async def test_a_missing_or_wrong_token_is_an_unauthorized_error():
    client, _, recipe, base = daemon(token="tok")
    for token in (None, "wrong"):
        with pytest.raises(RunError) as err:
            await daemon_runner(client, base, token)(recipe)
        assert err.value.code == "unauthorized" and err.value.http_status == 401


async def test_an_unreachable_daemon_is_a_clear_error():
    recipe = make()
    async with httpx.AsyncClient() as client:
        with pytest.raises(RunError) as err:
            await daemon_runner(client, "http://127.0.0.1:1", None)(recipe)
    assert err.value.code == "daemon_unreachable"


async def test_a_running_daemon_is_detected_and_a_closed_port_is_not():
    client, _, _, base = daemon()
    assert await daemon_is_running(client, base) is True
    async with httpx.AsyncClient() as real:
        assert await daemon_is_running(real, "http://127.0.0.1:1") is False


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1", "http://127.0.0.1:8750"),
        ("0.0.0.0", "http://127.0.0.1:8750"),
        ("localhost", "http://localhost:8750"),
        ("::1", "http://[::1]:8750"),
    ],
)
def test_the_daemon_address_a_client_should_use(host, expected):
    config = Config(server=ServerConfig(host=host), token=SecretStr("t"))
    assert daemon_base_url(config) == expected


# --- notification -----------------------------------------------------------------------


def test_the_notify_command_is_told_which_recipes_failed(tmp_path: Path):
    out = tmp_path / "failed.txt"
    code = notify(f'echo "$API_EVERYTHING_FAILED_RECIPES" > "{out}"', ["a.one", "b.two"])
    assert code == 0
    assert out.read_text().strip() == "a.one,b.two"


def test_a_failing_notify_command_reports_its_exit_code():
    assert notify("exit 7", ["a.one"]) == 7
