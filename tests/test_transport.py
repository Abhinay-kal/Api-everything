"""Tests for WebSocket and SSE capture (`matcher.transport`)."""

from __future__ import annotations

from api_everything.engine import parse_sse_events
from api_everything.recipe.schema import Recipe


def test_parse_sse_events_extracts_json_and_skips_pings():
    raw = (
        b": keepalive\n\n"
        b'data: {"id": 1, "msg": "hi"}\n\n'
        b"event: update\ndata: {\ndata: \"id\": 2\ndata: }\n\n"
        b"data: [DONE]\n\n"
    )
    events = parse_sse_events(raw)
    assert events == [{"id": 1, "msg": "hi"}, {"id": 2}]


def test_matcher_accepts_transport_values():
    for transport in ("http", "ws", "sse"):
        r = Recipe.model_validate(
            {
                "schema_version": 1,
                "name": "demo.stream",
                "url": "https://example.com/",
                "matcher": {"url_regex": r"/stream", "transport": transport},
                "check": {"expect": [{"path": "$.id"}]},
            }
        )
        assert r.matcher.transport == transport
