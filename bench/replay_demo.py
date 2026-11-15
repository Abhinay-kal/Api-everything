"""The core claim, in 30 seconds: replaying a captured request fails; capturing works.

    uv run python bench/replay_demo.py

A demo site mints a single-use token on every page load and its JSON API accepts a token once.
That is how real sites protect their internal endpoints (fresh per-request tokens, session
state). The demo then does what each kind of tool would do:

  1. a "replay" tool records the exact request the browser made and sends it again;
  2. Api-everything loads the page in a real browser and reads the response the page received.

It runs against the local mock site only. It is not a measurement of any real site.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time

import httpx
from harness import free_port

from api_everything.config import LimitsConfig
from api_everything.driver import ChromeDriver
from api_everything.engine import run_recipe
from api_everything.recipe import Recipe


def recipe_for(base: str) -> Recipe:
    return Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "mock.items",
            "url": f"{base}/page#/api/items",
            "matcher": {"url_regex": r"/api/items"},
            "check": {"expect": [{"path": "$.items"}]},
        }
    )


async def main() -> int:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    site = subprocess.Popen(
        [sys.executable, "-m", "api_everything.mock_site"],
        env=dict(os.environ, MOCK_SITE_PORT=str(port)),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{base}/healthz", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.1)

        async with ChromeDriver() as driver:
            print("1. A replay tool records the request the browser made...")
            async with driver.lease_context() as context:
                page = await context.new_page()
                async with page.expect_response(lambda r: "/api/items" in r.url) as pending:
                    await page.goto(f"{base}/page#/api/items", wait_until="commit")
                response = await pending.value
                request = response.request
                headers = await request.all_headers()
                print(f"   the browser's own call: HTTP {response.status}")
                token = headers.get("x-mock-token", "")[:6]
                print(f"   it carried a one-time token: x-mock-token: {token}... (shortened)")

            print("\n   ...and replays it, byte for byte, a moment later:")
            replay = httpx.get(request.url, headers=headers)
            print(f"   replayed request: HTTP {replay.status_code}  {replay.json()}")
            replay_blocked = replay.status_code == 403

            print("\n2. Api-everything loads the page in a real browser and reads the response.")
            results = []
            for attempt in (1, 2, 3):
                result = await run_recipe(
                    driver, recipe_for(base), limits=LimitsConfig(), deadline_seconds=30
                )
                results.append(result)
                print(f"   run {attempt}: HTTP {result.meta['status']}  "
                      f"{len(result.data['items'])} items in {result.meta['duration_ms']} ms")
            capture_works = all(r.meta["status"] == 200 for r in results)

        print("\nResult:")
        print(f"  replay blocked (403):        {'yes' if replay_blocked else 'NO'}")
        print(f"  capture works every time:    {'yes' if capture_works else 'NO'}")
        return 0 if replay_blocked and capture_works else 1
    finally:
        site.terminate()
        site.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
