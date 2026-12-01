"""Actions, params, collect modes, extraction and hooks, against the interactive mock page."""

from __future__ import annotations

import pytest

from api_everything.config import LimitsConfig
from api_everything.engine import RunError, run_recipe
from api_everything.mock_site.app import ITEMS
from api_everything.recipe import Recipe

LIMITS = LimitsConfig()
MORE = {"action": "click", "selector": "#more"}


def feed_recipe(base: str, actions: list[dict], **fields) -> Recipe:
    """A recipe on the interactive page that captures `/api/feed` calls."""
    data = {
        "schema_version": 1,
        "name": "mock.feed",
        "url": f"{base}/page-interactive",
        "actions": actions,
        "matcher": {"url_regex": r"/api/feed"},
        "check": {"expect": [{"path": "$.items"}]},
    }
    data.update(fields)
    return Recipe.model_validate(data)


def items_recipe(base: str, **fields) -> Recipe:
    """A recipe on the simple page that captures `/api/items` on load."""
    data = {
        "schema_version": 1,
        "name": "mock.items",
        "url": f"{base}/page#/api/items",
        "matcher": {"url_regex": r"/api/items"},
        "check": {"expect": [{"path": "$.items"}]},
    }
    data.update(fields)
    return Recipe.model_validate(data)


async def run(driver, recipe, params=None, **kwargs):
    kwargs.setdefault("limits", LIMITS)
    kwargs.setdefault("deadline_seconds", 20)
    return await run_recipe(driver, recipe, params, **kwargs)


# --- actions ----------------------------------------------------------------------------


async def test_type_and_click_drive_the_page(driver, mock_site):
    recipe = items_recipe(
        mock_site,
        url=f"{mock_site}/page-interactive",
        matcher={"url_regex": r"/api/items\?q="},
        actions=[
            {"action": "type", "selector": "#q", "text": "item 3"},
            {"action": "click", "selector": "#search"},
        ],
    )
    result = await run(driver, recipe)
    assert result.data == {"items": [{"id": 3, "title": "Item 3"}]}


async def test_wait_action_pauses_the_run(driver, mock_site):
    recipe = feed_recipe(mock_site, [{"action": "wait", "ms": 400}, MORE])
    result = await run(driver, recipe)
    assert result.data["page"] == 1
    assert result.meta["duration_ms"] >= 400


async def test_a_goto_action_loads_another_page(driver, mock_site):
    recipe = items_recipe(
        mock_site,
        url=f"{mock_site}/page-empty",
        actions=[{"action": "goto", "url": f"{mock_site}/page#/api/items"}],
    )
    result = await run(driver, recipe)
    assert result.data == {"items": ITEMS}


async def test_scroll_loads_more_and_until_end_stops_when_the_page_stops_growing(
    driver, mock_site
):
    recipe = feed_recipe(
        mock_site,
        [{"action": "scroll", "times": 8, "until_end": True, "pause_ms": 400}],
        collect="all",
        settle_ms=300,
    )
    result = await run(driver, recipe)
    assert [page["page"] for page in result.data] == [1, 2, 3]  # the page caps at three


async def test_a_missing_selector_is_an_action_failure_that_names_the_step(driver, mock_site):
    recipe = feed_recipe(mock_site, [{"action": "click", "selector": "#does-not-exist"}])
    with pytest.raises(RunError) as err:
        await run(driver, recipe, action_timeout_seconds=1)
    assert err.value.code == "action_failed"
    assert "actions[0] (click)" in err.value.message
    assert err.value.meta["step"] == "actions[0] (click)"


async def test_an_unreachable_start_url_is_an_action_failure(driver):
    recipe = items_recipe("http://127.0.0.1:9")  # nothing listens on port 9
    with pytest.raises(RunError) as err:
        await run(driver, recipe)
    assert err.value.code == "action_failed"
    assert "goto" in err.value.message


# --- collect modes ----------------------------------------------------------------------


async def test_collect_all_returns_every_match_in_arrival_order(driver, mock_site):
    recipe = feed_recipe(mock_site, [MORE, MORE, MORE], collect="all", settle_ms=300)
    result = await run(driver, recipe)
    assert [page["page"] for page in result.data] == [1, 2, 3]
    assert result.meta["count"] == 3


async def test_collect_first_stops_at_the_first_match(driver, mock_site):
    recipe = feed_recipe(mock_site, [MORE, MORE, MORE], collect="first")
    result = await run(driver, recipe)
    assert result.data["page"] == 1
    assert result.meta["count"] == 1


async def test_collect_all_respects_max_count(driver, mock_site):
    recipe = feed_recipe(mock_site, [MORE, MORE, MORE], collect="all", max_count=2)
    result = await run(driver, recipe)
    assert [page["page"] for page in result.data] == [1, 2]


async def test_the_server_cap_beats_the_recipe_max_count(driver, mock_site):
    recipe = feed_recipe(mock_site, [MORE, MORE, MORE], collect="all", max_count=500)
    result = await run(driver, recipe, limits=LimitsConfig(max_collect_count=1))
    assert len(result.data) == 1


async def test_collect_all_caps_the_total_size_not_just_each_body(driver, mock_site):
    recipe = feed_recipe(mock_site, [MORE, MORE, MORE], collect="all", settle_ms=300)
    with pytest.raises(RunError) as err:
        # Each feed page is about 165 bytes, so one fits but all three together do not.
        await run(driver, recipe, limits=LimitsConfig(max_body_bytes=400))
    assert err.value.code == "response_too_large"


# --- params -----------------------------------------------------------------------------


async def test_params_fill_the_url_and_are_url_encoded(driver, mock_site):
    recipe = items_recipe(
        mock_site,
        url=f"{mock_site}/page#/api/items?q={{{{q}}}}",
        params={"q": {}},
        check={"params": {"q": "x"}, "expect": [{"path": "$.items"}]},
    )
    found = await run(driver, recipe, {"q": "item 4"})
    assert found.data == {"items": [{"id": 4, "title": "Item 4"}]}

    nasty = await run(driver, recipe, {"q": "a&b=c"})
    assert nasty.data == {"items": []}
    # It could not add a new query part: the site saw only `q` (values are masked in meta).
    assert nasty.meta["matched_url"].endswith("/api/items?q=*")


async def test_params_fill_action_fields(driver, mock_site):
    recipe = items_recipe(
        mock_site,
        url=f"{mock_site}/page-interactive",
        matcher={"url_regex": r"/api/items\?q="},
        params={"q": {}},
        actions=[
            {"action": "type", "selector": "#q", "text": "{{q}}"},
            {"action": "click", "selector": "#search"},
        ],
        check={"params": {"q": "x"}, "expect": [{"path": "$.items"}]},
    )
    result = await run(driver, recipe, {"q": "item 5"})
    assert result.data == {"items": [{"id": 5, "title": "Item 5"}]}


async def test_bad_params_fail_before_any_browser_work(driver, mock_site):
    recipe = items_recipe(
        mock_site,
        url=f"{mock_site}/page#/api/items?q={{{{q}}}}",
        params={"q": {}},
        check={"params": {"q": "x"}, "expect": [{"path": "$.items"}]},
    )
    for bad in ({}, {"q": "x", "extra": "y"}):
        with pytest.raises(RunError) as err:
            await run(driver, recipe, bad)
        assert err.value.code == "invalid_params"
        assert err.value.http_status == 400


# --- extraction and hooks ---------------------------------------------------------------


async def test_extract_returns_a_list_for_every_path(driver, mock_site):
    recipe = items_recipe(
        mock_site,
        extract={"titles": "$.items[*].title", "first_id": "$.items[0].id", "none": "$.nope"},
    )
    result = await run(driver, recipe)
    assert result.data == {
        "titles": [item["title"] for item in ITEMS],
        "first_id": [1],
        "none": [],
    }


async def test_extract_applies_to_each_match_in_collect_all(driver, mock_site):
    recipe = feed_recipe(
        mock_site,
        [MORE, MORE],
        collect="all",
        settle_ms=300,
        extract={"ids": "$.items[*].id"},
    )
    result = await run(driver, recipe)
    assert result.data == [{"ids": [11, 12, 13, 14, 15]}, {"ids": [21, 22, 23, 24, 25]}]


async def test_a_hook_reshapes_the_final_data_and_sees_the_params(driver, mock_site):
    recipe = items_recipe(
        mock_site,
        url=f"{mock_site}/page#/api/items?q={{{{q}}}}",
        params={"q": {}},
        check={"params": {"q": "x"}, "expect": [{"path": "$.items"}]},
    )
    seen = {}

    def hook(data, params):
        seen.update(params)
        return {"count": len(data["items"])}

    result = await run(driver, recipe, {"q": "item"}, hook=hook)
    assert result.data == {"count": 5}
    assert seen == {"q": "item"}


async def test_a_failing_hook_is_a_500_that_does_not_leak_details(driver, mock_site):
    def hook(data, params):
        raise KeyError("secret detail")

    with pytest.raises(RunError) as err:
        await run(driver, items_recipe(mock_site), hook=hook)
    assert err.value.code == "hook_failed"
    assert err.value.http_status == 500
    assert "secret detail" not in err.value.message


async def test_nan_is_not_valid_json_even_though_python_would_parse_it(driver, mock_site):
    recipe = items_recipe(mock_site, url=f"{mock_site}/page#/api/nan")
    recipe = recipe.model_copy(update={"matcher": recipe.matcher.model_copy(
        update={"url_regex": r"/api/nan"})})
    with pytest.raises(RunError) as err:
        await run(driver, recipe)
    assert err.value.code == "not_json"


# --- logged-out detection ---------------------------------------------------------------


async def test_a_logged_out_landing_is_login_required_and_names_the_command(driver, mock_site):
    recipe = items_recipe(
        mock_site,
        session="profile:demo",
        url=f"{mock_site}/page-gated",
        logged_out_url_regex=r"/login$",
    )
    with pytest.raises(RunError) as err:
        await run(driver, recipe, deadline_seconds=30)
    assert err.value.code == "login_required"
    assert err.value.http_status == 401
    assert "api-everything login demo" in err.value.message
    assert err.value.meta["profile"] == "demo"


async def test_login_required_without_a_profile_says_there_is_no_profile(driver, mock_site):
    recipe = items_recipe(
        mock_site, url=f"{mock_site}/page-gated", logged_out_url_regex=r"/login$"
    )
    with pytest.raises(RunError) as err:
        await run(driver, recipe, deadline_seconds=30)
    assert err.value.code == "login_required"
    assert "no profile" in err.value.message


async def test_a_logged_in_run_is_unaffected_by_the_logged_out_pattern(driver, mock_site):
    recipe = items_recipe(mock_site, logged_out_url_regex=r"/login$")
    result = await run(driver, recipe)
    assert result.data == {"items": ITEMS}


# --- eval -------------------------------------------------------------------------------


async def test_eval_is_refused_unless_the_operator_allows_it(driver, mock_site):
    recipe = feed_recipe(
        mock_site, [{"action": "eval", "script": "document.getElementById('more').click()"}]
    )
    with pytest.raises(RunError) as err:
        await run(driver, recipe)
    assert err.value.code == "eval_not_allowed"
    assert err.value.http_status == 403

    allowed = await run(driver, recipe, allow_eval=True)
    assert allowed.data["page"] == 1
