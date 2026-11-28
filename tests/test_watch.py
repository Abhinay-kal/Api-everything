"""Tests for `api-everything watch` diffing and webhook delivery."""

from __future__ import annotations

import json

import httpx

from api_everything.watch import compute_diff, watch_recipe


def test_compute_diff_full_and_key_path():
    assert compute_diff({"a": 1}, {"a": 1}) == {"changed": False, "data": None}
    assert compute_diff({"a": 1}, {"a": 2}) == {"changed": True, "data": {"a": 2}}

    prev = {"hits": [{"id": 1}, {"id": 2}]}
    curr = {"hits": [{"id": 1}, {"id": 2}, {"id": 3}]}
    diff = compute_diff(prev, curr, key_path="$.hits[*]")
    assert diff == {"changed": True, "added": [{"id": 3}]}


async def test_watch_recipe_posts_to_webhook_only_on_change():
    responses = [
        {"data": {"hits": [{"id": 1}]}, "meta": {"status": 200}},
        {"data": {"hits": [{"id": 1}]}, "meta": {"status": 200}},
        {"data": {"hits": [{"id": 1}, {"id": 2}]}, "meta": {"status": 200}},
    ]
    webhooks: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/run/demo.feed":
            return httpx.Response(200, json=responses.pop(0))
        if request.url.path == "/hook":
            webhooks.append(json.loads(request.content))
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        code = await watch_recipe(
            "demo.feed",
            base_url="http://127.0.0.1:8750",
            interval_seconds=0.0,
            webhook_url="http://127.0.0.1:8750/hook",
            key_path="$.hits[*]",
            max_runs=3,
            say=lambda _: None,
            client=client,
        )
    assert code == 0
    assert len(webhooks) == 1
    assert webhooks[0]["added"] == [{"id": 2}]
