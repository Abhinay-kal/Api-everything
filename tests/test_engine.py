"""The engine against the token-gated mock site, driven by real Chrome."""

from __future__ import annotations

import httpx
import pytest

from api_everything.config import LimitsConfig
from api_everything.engine import RunError, run_recipe
from api_everything.mock_site.app import ITEMS
from api_everything.recipe import Recipe

LIMITS = LimitsConfig()


def recipe_for(base: str, target: str = "/api/items", **matcher) -> Recipe:
    return Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "mock.items",
            "url": f"{base}/page#{target}",
            "matcher": {"url_regex": r"/api/items", **matcher},
            "check": {"expect": [{"path": "$.items"}]},
        }
    )


async def test_capture_returns_the_json_the_page_received(driver, mock_site):
    result = await run_recipe(driver, recipe_for(mock_site), limits=LIMITS, deadline_seconds=15)
    assert result.data == {"items": ITEMS}
    assert result.meta["status"] == 200
    assert result.meta["count"] == 1
    assert result.meta["recipe"] == "mock.items"
    assert result.meta["matched_url"].endswith("/api/items")


async def test_matching_sees_the_full_url_but_meta_shows_only_its_structure(driver, mock_site):
    recipe = recipe_for(mock_site, target="/api/items?q=item%202", url_regex=r"/api/items\?q=item")
    result = await run_recipe(driver, recipe, limits=LIMITS, deadline_seconds=15)
    assert result.data == {"items": [ITEMS[1]]}  # the pattern needed the query value to match
    assert result.meta["matched_url"].endswith("/api/items?q=*")


async def test_replaying_the_captured_request_fails_but_capture_keeps_working(driver, mock_site):
    """The core claim: a replayed request is rejected, a fresh browser load is not."""
    # What a HAR-replay tool sees: the exact request the browser sent, token included.
    async with driver.lease_context() as context:
        page = await context.new_page()
        async with page.expect_response(lambda r: "/api/items" in r.url, timeout=15000) as pending:
            await page.goto(f"{mock_site}/page#/api/items", wait_until="commit")
        response = await pending.value
        assert response.status == 200  # the browser's own request succeeded
        request = response.request
        replay_headers = await request.all_headers()
        replay_url = request.url

    replay = httpx.get(replay_url, headers=replay_headers)
    assert replay.status_code == 403
    assert replay.json() == {"error": "token_missing_or_used"}

    # Capture mints a fresh token each time, so it still works, repeatedly.
    for _ in range(2):
        result = await run_recipe(driver, recipe_for(mock_site), limits=LIMITS, deadline_seconds=15)
        assert result.data == {"items": ITEMS}


async def test_query_parameters_reach_the_site(driver, mock_site):
    recipe = recipe_for(mock_site, target="/api/items?q=item%203")
    result = await run_recipe(driver, recipe, limits=LIMITS, deadline_seconds=15)
    assert result.data == {"items": [{"id": 3, "title": "Item 3"}]}


async def test_a_non_json_body_is_an_error(driver, mock_site):
    recipe = recipe_for(mock_site, target="/api/text", url_regex=r"/api/text")
    with pytest.raises(RunError) as err:
        await run_recipe(driver, recipe, limits=LIMITS, deadline_seconds=15)
    assert err.value.code == "not_json"
    assert err.value.http_status == 502


async def test_an_oversized_body_is_an_error_not_truncated(driver, mock_site):
    recipe = recipe_for(mock_site, target="/api/big?bytes=5000", url_regex=r"/api/big")
    with pytest.raises(RunError) as err:
        await run_recipe(
            driver, recipe, limits=LimitsConfig(max_body_bytes=1000), deadline_seconds=15
        )
    assert err.value.code == "response_too_large"


async def test_a_non_2xx_match_is_an_upstream_error_with_the_status(driver, mock_site):
    recipe = recipe_for(mock_site, target="/api/error?key=SECRET", url_regex=r"/api/error")
    with pytest.raises(RunError) as err:
        await run_recipe(driver, recipe, limits=LIMITS, deadline_seconds=15)
    assert err.value.code == "upstream_error"
    assert err.value.meta["status"] == 500
    assert err.value.meta["matched_url"].endswith("/api/error?key=*")  # the value never shows


async def test_accept_status_allows_a_deliberate_non_2xx_capture(driver, mock_site):
    recipe = recipe_for(
        mock_site, target="/api/error", url_regex=r"/api/error", accept_status=[500]
    )
    result = await run_recipe(driver, recipe, limits=LIMITS, deadline_seconds=15)
    assert result.data == {"error": "boom"}
    assert result.meta["status"] == 500


async def test_no_match_returns_a_deadline_error_that_lists_what_was_seen(driver, mock_site):
    recipe = recipe_for(mock_site, url_regex=r"/never-requested")
    # The deadline must be long enough for the page to load even on a busy machine, or
    # nothing has been "seen" yet when it expires. It is still the deadline that ends the run.
    with pytest.raises(RunError) as err:
        await run_recipe(driver, recipe, limits=LIMITS, deadline_seconds=6)
    assert err.value.code == "deadline_exceeded"
    assert err.value.http_status == 504
    assert "/api/items" in err.value.meta["seen"]
    assert 5500 <= err.value.meta["duration_ms"] < 9000


async def test_a_page_that_makes_no_call_hits_the_deadline(driver, mock_site):
    recipe = recipe_for(mock_site)
    recipe = recipe.model_copy(update={"url": f"{mock_site}/page-empty"})
    with pytest.raises(RunError) as err:
        await run_recipe(driver, recipe, limits=LIMITS, deadline_seconds=6)
    assert err.value.code == "deadline_exceeded"
    assert err.value.meta["seen"] == ["/page-empty"]


async def test_runs_do_not_share_cookies(driver, mock_site):
    """Each run gets its own isolated context."""
    async with driver.lease_context() as first:
        await first.add_cookies([{"name": "k", "value": "v", "url": mock_site}])
        assert len(await first.cookies()) == 1
    async with driver.lease_context() as second:
        assert await second.cookies() == []
