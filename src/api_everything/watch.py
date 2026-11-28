"""`api-everything watch`: poll a recipe and emit JSON diffs or webhook notifications."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx

from api_everything.recipe.jsonpath import find_all


def compute_diff(previous: Any, current: Any, *, key_path: str | None = None) -> dict[str, Any]:
    """Compare `current` against `previous` (optionally extracting list items via `key_path`)."""
    if key_path:
        prev_items = find_all(key_path, previous)
        curr_items = find_all(key_path, current)
        prev_set = {json.dumps(x, sort_keys=True, default=str) for x in prev_items}
        added = [
            x for x in curr_items if json.dumps(x, sort_keys=True, default=str) not in prev_set
        ]
        return {"changed": bool(added), "added": added}
    changed = json.dumps(previous, sort_keys=True, default=str) != json.dumps(
        current, sort_keys=True, default=str
    )
    return {"changed": changed, "data": current if changed else None}


async def watch_recipe(
    recipe_name: str,
    *,
    base_url: str,
    params: dict[str, Any] | None = None,
    token: str | None = None,
    interval_seconds: float = 60.0,
    webhook_url: str | None = None,
    key_path: str | None = None,
    max_runs: int | None = None,
    say: Callable[[str], None] = print,
    client: httpx.AsyncClient | None = None,
) -> int:
    """Poll `/v1/run/{recipe_name}` and notify on changes. Returns 0 on clean completion."""
    owns = client is None
    http = client or httpx.AsyncClient(timeout=60.0)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    previous: Any = None
    has_baseline = False
    runs = 0
    try:
        while max_runs is None or runs < max_runs:
            runs += 1
            res = await http.post(
                f"{base_url.rstrip('/')}/v1/run/{recipe_name}",
                json=params or {},
                headers=headers,
            )
            if res.status_code != 200:
                say(f"watch error ({res.status_code}): {res.text[:200]}")
            else:
                data = res.json().get("data")
                if not has_baseline:
                    previous = data
                    has_baseline = True
                    say(f"[watch] baseline captured for {recipe_name}")
                else:
                    diff = compute_diff(previous, data, key_path=key_path)
                    previous = data
                    if diff["changed"]:
                        payload = {"recipe": recipe_name, **diff}
                        say(json.dumps(payload, ensure_ascii=False))
                        if webhook_url:
                            await http.post(webhook_url, json=payload)
            if max_runs is not None and runs >= max_runs:
                break
            await asyncio.sleep(interval_seconds)
    finally:
        if owns:
            await http.aclose()
    return 0
