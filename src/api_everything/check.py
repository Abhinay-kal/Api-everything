"""Live checks: run a recipe with its sample parameters and test the result.

A check passes only if the run succeeds AND every assertion in the recipe's `check:` block
holds, so a site that still answers 200 but changed its data shape is caught. Checks run one
after another, never in parallel, to stay polite to the sites.

If a daemon is already running, checks go through it (so they share its Chrome and its profile
locks, queue and rate limiter). Otherwise a private pool is started just for the checks.
Live checks are never run by hosted CI: they run on your own machine, by hand or on a schedule.
"""

from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from api_everything.config import Config
from api_everything.engine import RunResult
from api_everything.errors import RunError
from api_everything.hooks import load_hooks
from api_everything.pool import Pool
from api_everything.recipe import Recipe
from api_everything.recipe.loader import LoadedRecipes

Runner = Callable[[Recipe], Awaitable[RunResult]]
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class CheckSelectionError(Exception):
    """The user asked for recipes that do not exist, or for nothing at all."""


@dataclass
class CheckResult:
    recipe: str
    ok: bool
    detail: str
    duration_ms: int
    debug_events: list[dict[str, Any]] = field(default_factory=list)


def is_local(recipe: Recipe) -> bool:
    """True for recipes that point at this machine, such as the mock-site demo."""
    return (urlsplit(recipe.url).hostname or "") in _LOCAL_HOSTS


def select_recipes(
    loaded: LoadedRecipes,
    names: Iterable[str],
    *,
    everything: bool,
    include_local: bool,
    include_experimental: bool = False,
) -> list[Recipe]:
    names = list(names)
    if names and everything:
        raise CheckSelectionError("give recipe names or --all, not both")
    if not names and not everything:
        raise CheckSelectionError("name the recipes to check, or use --all")
    if names:
        unknown = [name for name in names if name not in loaded.recipes]
        if unknown:
            raise CheckSelectionError(f"unknown recipe(s): {', '.join(unknown)}")
        return [loaded.recipes[name] for name in names]
    chosen = [loaded.recipes[name] for name in sorted(loaded.recipes)]
    if not include_local:
        chosen = [r for r in chosen if not is_local(r)]
    if not include_experimental:
        chosen = [r for r in chosen if r.status != "experimental"]
    return chosen


async def check_recipes(recipes: Iterable[Recipe], run: Runner) -> list[CheckResult]:
    results: list[CheckResult] = []
    for recipe in recipes:
        started = time.perf_counter()
        debug_events: list[dict[str, Any]] = []
        try:
            result = await run(recipe)
            debug_events = list(result.meta.get("debug_capture", []))
        except RunError as err:
            ok, detail = False, f"{err.code}: {err.message}"
            debug_events = list(err.meta.get("debug_capture", []))
        else:
            failures = [
                problem
                for expectation in recipe.check.expect
                for problem in expectation.failures(result.data)
            ]
            ok, detail = not failures, "; ".join(failures) or "ok"
        results.append(
            CheckResult(
                recipe.name,
                ok,
                detail,
                int((time.perf_counter() - started) * 1000),
                debug_events=debug_events,
            )
        )
    return results


def daemon_base_url(config: Config) -> str:
    """Where a running daemon would be listening, as a client should address it."""
    host = config.server.host
    if host in ("0.0.0.0", "::", ""):
        host = "127.0.0.1"
    if ":" in host:  # a bare IPv6 literal needs brackets in a URL
        host = f"[{host}]"
    return f"http://{host}:{config.server.port}"


async def daemon_is_running(client: httpx.AsyncClient, base_url: str) -> bool:
    try:
        response = await client.get(f"{base_url}/healthz", timeout=1.0)
    except httpx.HTTPError:
        return False
    return response.status_code == 200 and response.json().get("status") == "ok"


def daemon_runner(client: httpx.AsyncClient, base_url: str, token: str | None) -> Runner:
    """A runner that asks a running daemon, so checks share its browser and limits."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}

    async def run(recipe: Recipe) -> RunResult:
        try:
            response = await client.get(
                f"{base_url}/v1/run/{recipe.name}",
                params=recipe.check.params,
                headers=headers,
                timeout=120.0,
            )
        except httpx.HTTPError as exc:
            raise RunError(
                "daemon_unreachable", f"could not reach the daemon: {type(exc).__name__}"
            ) from exc
        body = response.json()
        if response.status_code != 200:
            error = body.get("error", {})
            raise RunError(
                error.get("code", "daemon_error"),
                error.get("message", f"the daemon answered {response.status_code}"),
                http_status=response.status_code,
                meta=body.get("meta"),
            )
        return RunResult(data=body["data"], meta=body.get("meta", {}))

    return run


async def run_locally(
    config: Config, loaded: LoadedRecipes, recipes: list[Recipe], *, debug_capture: bool = False
):
    """Check with a private pool (no daemon running): start Chrome, run, shut it down."""
    pool = Pool(config)
    hooks = load_hooks(config.hooks_dir, loaded.recipes.values())
    await pool.start()
    try:

        async def run(recipe: Recipe) -> RunResult:
            return await pool.run(
                recipe,
                recipe.check.params,
                hook=hooks.get(recipe.name),
                debug_capture=debug_capture,
            )

        return await check_recipes(recipes, run)
    finally:
        await pool.stop()


def notify(command: str, failed: list[str]) -> int:
    """Run the operator's own notification command, telling it which recipes failed."""
    env = dict(os.environ, API_EVERYTHING_FAILED_RECIPES=",".join(failed))
    try:
        return subprocess.run(command, shell=True, env=env, timeout=30, check=False).returncode
    except subprocess.TimeoutExpired:
        return 124
