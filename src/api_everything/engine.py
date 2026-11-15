"""The capture engine: run one recipe and return what the page itself received.

The engine only reads. It opens the page in a real browser context and listens for the
response that matches the recipe, so the browser produces any token the site needs. It never
sends, alters or replays a request.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import Response

from api_everything.config import LimitsConfig
from api_everything.driver import BrowserDriver
from api_everything.recipe import Recipe

# How many distinct response paths a deadline error reports, so the message stays small and
# never carries query strings (which can hold personal search terms).
_SEEN_LIMIT = 20


class RunError(Exception):
    """A run failed. `code` is the stable machine-readable error code."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        http_status: int = 502,
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.meta = meta or {}


@dataclass
class RunResult:
    data: Any
    meta: dict[str, Any] = field(default_factory=dict)


async def run_recipe(
    driver: BrowserDriver,
    recipe: Recipe,
    *,
    limits: LimitsConfig,
    deadline_seconds: float,
) -> RunResult:
    started = time.perf_counter()
    pattern = re.compile(recipe.matcher.url_regex)
    seen_paths: list[str] = []

    def elapsed_ms() -> int:
        return int((time.perf_counter() - started) * 1000)

    def remember(response: Response) -> None:
        path = urlsplit(response.url).path
        if path not in seen_paths and len(seen_paths) < _SEEN_LIMIT:
            seen_paths.append(path)

    def is_match(response: Response) -> bool:
        return pattern.search(response.url) is not None

    try:
        async with asyncio.timeout(deadline_seconds):
            async with driver.isolated_context() as context:
                page = await context.new_page()
                page.on("response", remember)
                # timeout=0 turns off Playwright's own timer; the deadline above bounds the run.
                async with page.expect_response(is_match, timeout=0) as pending:
                    await page.goto(recipe.url, wait_until="commit")
                response = await pending.value
                matched_url, status = response.url, response.status

                if not recipe.matcher.accepts_status(status):
                    raise RunError(
                        "upstream_error",
                        f"the site answered {status} instead of an accepted status",
                        meta={"recipe": recipe.name, "status": status, "matched_url": matched_url},
                    )

                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > limits.max_body_bytes:
                    raise _too_large(recipe, status, matched_url, limits)
                body = await response.body()
                if len(body) > limits.max_body_bytes:
                    raise _too_large(recipe, status, matched_url, limits)
    except TimeoutError:
        raise RunError(
            "deadline_exceeded",
            f"no matching response within {deadline_seconds:g}s",
            http_status=504,
            meta={"recipe": recipe.name, "duration_ms": elapsed_ms(), "seen": list(seen_paths)},
        ) from None

    try:
        data = json.loads(body)
    except ValueError:
        raise RunError(
            "not_json",
            "the matched response is not valid JSON",
            meta={"recipe": recipe.name, "status": status, "matched_url": matched_url},
        ) from None

    return RunResult(
        data=data,
        meta={
            "recipe": recipe.name,
            "matched_url": matched_url,
            "status": status,
            "duration_ms": elapsed_ms(),
            "count": 1,
        },
    )


def _too_large(recipe: Recipe, status: int, matched_url: str, limits: LimitsConfig) -> RunError:
    return RunError(
        "response_too_large",
        f"the matched response is larger than {limits.max_body_bytes} bytes; "
        "it is never truncated",
        meta={"recipe": recipe.name, "status": status, "matched_url": matched_url},
    )
