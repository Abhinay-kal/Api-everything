"""`meta.matched_url` shows structure only: a key or token in a captured URL never reaches a caller.

The run state is driven here with stand-in responses, so every path that builds a
`matched_url` (a match, a WebSocket frame, and each error) is covered without a browser.
"""

from __future__ import annotations

import asyncio

import pytest

from api_everything.config import LimitsConfig
from api_everything.engine import _RunState, public_url
from api_everything.recipe import Recipe

KEYED = "https://abc-dsn.algolia.net/1/indexes/Item_dev/query?x-algolia-api-key=SECRET&q=hi"
SHOWN = "https://abc-dsn.algolia.net/1/indexes/Item_dev/query?x-algolia-api-key=*&q=*"


@pytest.mark.parametrize(
    ("url", "shown"),
    [
        (KEYED, SHOWN),
        ("https://example.com/api/items", "https://example.com/api/items"),
        ("https://example.com/api?", "https://example.com/api"),
        ("https://example.com/api?SECRET", "https://example.com/api?*"),  # no `=`: masked whole
        ("https://example.com/api?a=&b=1&&c", "https://example.com/api?a=*&b=*&*"),
        ("https://example.com/api?a=1;token=SECRET", "https://example.com/api?a=*"),
        ("https://user:SECRET@example.com/api", "https://example.com/api"),
        ("https://example.com/api#SECRET", "https://example.com/api"),
        ("http://127.0.0.1:8799/api/items?q=SECRET", "http://127.0.0.1:8799/api/items?q=*"),
        ("http://[::1]:8799/api?k=SECRET", "http://[::1]:8799/api?k=*"),
        ("wss://example.com/socket?token=SECRET", "wss://example.com/socket?token=*"),
    ],
)
def test_public_url_keeps_structure_and_masks_values(url, shown):
    assert public_url(url) == shown
    assert "SECRET" not in public_url(url)


def test_public_url_is_deterministic():
    assert public_url(KEYED) == public_url(KEYED)


# --- every path that builds matched_url ------------------------------------------------------


def recipe(**matcher) -> Recipe:
    return Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "demo.search",
            "url": "https://example.com/",
            "matcher": {"url_regex": r"/query(\?|$)", **matcher},
            "check": {"expect": [{"path": "$.hits"}]},
        }
    )


class FakeResponse:
    def __init__(self, status=200, body=b'{"hits": []}', headers=None):
        self.url, self.status, self.headers, self._body = KEYED, status, headers or {}, body

    async def body(self) -> bytes:
        return self._body


def captured(response: FakeResponse, limits: LimitsConfig | None = None) -> _RunState:
    state = _RunState(recipe(), limits or LimitsConfig())
    asyncio.run(state._capture(0, response))
    return state


def test_a_match_keeps_only_the_public_url():
    state = captured(FakeResponse())
    assert state.matches[0].url == SHOWN


def test_an_upstream_error_shows_only_the_public_url():
    state = captured(FakeResponse(status=500))
    assert state.upstream_error().meta["matched_url"] == SHOWN


def test_a_not_json_error_shows_only_the_public_url():
    state = captured(FakeResponse(body=b"not json"))
    assert state.problem.code == "not_json"
    assert state.problem.meta["matched_url"] == SHOWN


def test_a_too_large_error_shows_only_the_public_url():
    state = captured(
        FakeResponse(headers={"content-length": "999999"}), LimitsConfig(max_body_bytes=10)
    )
    assert state.problem.code == "response_too_large"
    assert state.problem.meta["matched_url"] == SHOWN


def test_an_sse_error_shows_only_the_public_url():
    state = _RunState(recipe(transport="sse"), LimitsConfig())
    asyncio.run(state._capture(0, FakeResponse(body=b"data: [DONE]\n\n")))
    assert state.problem.code == "not_json"
    assert state.problem.meta["matched_url"] == SHOWN


class FakeSocket:
    url = "wss://example.com/query?token=SECRET"

    def __init__(self) -> None:
        self.handlers: dict = {}

    def on(self, event, handler) -> None:
        self.handlers[event] = handler


def test_a_websocket_match_keeps_only_the_public_url():
    state = _RunState(recipe(transport="ws"), LimitsConfig())
    socket = FakeSocket()
    state.on_websocket(socket)
    socket.handlers["framereceived"]('{"hits": []}')
    assert state.matches[0].url == "wss://example.com/query?token=*"
