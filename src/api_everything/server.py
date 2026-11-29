"""The HTTP surface, versioned under /v1.

    GET|POST /v1/run/{recipe}   run a recipe (params as query string, or a JSON body on POST)
    GET      /v1/stream/{recipe} the same run, delivered item by item (SSE or NDJSON)
    GET      /v1/recipes        list recipes: name, params, session mode, flags
    GET      /v1/recipes/{name} one recipe's full definition
    GET      /v1/stats          queue depth, leases, latency percentiles, memory (token only)
    GET      /healthz           liveness, always open, reveals nothing

Safety rules, because this daemon can drive a browser that is logged in as you:

* It binds to 127.0.0.1 unless an API token is set (the config refuses otherwise).
* With a token set, every request except /healthz must carry `Authorization: Bearer <token>`.
* Without a token, only requests addressed to a loopback host name are served. A web page
  cannot make your browser reach this server under another name (DNS rebinding).
* A recipe that runs in a logged-in `profile:<name>` is refused unless a token is set, even on
  loopback, because any page or local process could otherwise trigger it as you.
* A POST must be `application/json`, which forces cross-origin callers through a CORS
  preflight that this server never approves. No CORS headers are ever sent.
* No auto-generated API docs are exposed by default (opt in with `--docs`).

Every answer, success or failure, uses one envelope:

    {"data": ..., "meta": {...}}                                   on success
    {"error": {"code": "...", "message": "..."}, "meta": {...}}    on failure
"""

from __future__ import annotations

import asyncio
import hmac
import json
import math
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Any

import psutil
from fastapi import FastAPI, Request
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse

from api_everything import __version__
from api_everything.cache import ResponseCache, Singleflight, make_cache_key
from api_everything.config import Config
from api_everything.engine import ItemSink, RunResult
from api_everything.errors import RunError
from api_everything.hooks import load_hooks
from api_everything.metrics import PROMETHEUS_CONTENT_TYPE, render_prometheus
from api_everything.openapi import enrich_openapi_schema
from api_everything.pipeline import PipelineError, probe_target, scaffold_recipe
from api_everything.pool import Pool
from api_everything.recipe import Recipe
from api_everything.recipe.loader import LoadedRecipes
from api_everything.recipe.params import bind_params
from api_everything.recipe.schema import plain_origin
from api_everything.reloader import RecipeReloader
from api_everything.runlog import log_run
from api_everything.ui import PLAYGROUND_HTML

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
# A JSON body of parameters is tiny; anything bigger is a mistake or an attack.
MAX_BODY_BYTES = 64 * 1024
DEADLINE_HEADER = "x-deadline-seconds"


def _error(
    code: str,
    message: str,
    http_status: int,
    meta: Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    meta = dict(meta or {})
    out_headers = dict(headers or {})
    if "retry_after" in meta:
        out_headers["Retry-After"] = str(meta["retry_after"])
    return JSONResponse(
        {"error": {"code": code, "message": message}, "meta": meta},
        status_code=http_status,
        headers=out_headers,
    )


def _from_run_error(err: RunError) -> JSONResponse:
    return _error(err.code, err.message, err.http_status, err.meta)


def _request_host(request: Request) -> str:
    """The host name the client addressed, without a port (handles bracketed IPv6)."""
    host = request.headers.get("host", "").strip().lower()
    if host.startswith("["):
        return host[1 : host.find("]")] if "]" in host else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    return value.strip() if scheme.lower() == "bearer" else ""


def _parse_deadline(request: Request) -> float | None:
    raw = request.headers.get(DEADLINE_HEADER)
    if raw is None:
        return None
    try:
        seconds = float(raw)
    except ValueError:
        seconds = float("nan")
    if not math.isfinite(seconds) or seconds <= 0:
        raise RunError(
            "invalid_params",
            f"the {DEADLINE_HEADER} header must be a positive number of seconds",
            http_status=400,
        )
    return seconds


async def _collect_params(request: Request) -> dict[str, Any]:
    """Parameters from the query string and, on POST, a JSON object body. Each given once."""
    params: dict[str, Any] = {}
    for key, value in request.query_params.multi_items():
        if key in params:
            raise RunError(
                "invalid_params", f"parameter {key!r} given more than once", http_status=400
            )
        params[key] = value
    if request.method != "POST":
        return params

    if not request.headers.get("content-type", "").lower().startswith("application/json"):
        raise RunError(
            "unsupported_media_type",
            "a POST body must be application/json",
            http_status=415,
        )
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise RunError("body_too_large", "the request body is too large", http_status=413)
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise RunError("body_too_large", "the request body is too large", http_status=413)
    if not raw:
        return params
    try:
        body = await request.json()
    except ValueError:
        raise RunError("invalid_params", "the body is not valid JSON", http_status=400) from None
    if not isinstance(body, dict):
        raise RunError("invalid_params", "the body must be a JSON object", http_status=400)
    for key, value in body.items():
        if key in params:
            raise RunError(
                "invalid_params",
                f"parameter {key!r} given in both the query string and the body",
                http_status=400,
            )
        if not isinstance(value, str | int | float | bool):
            raise RunError(
                "invalid_params", f"parameter {key!r} must be a string, number or boolean",
                http_status=400,
            )
        params[key] = value
    return params


def _memory_mb() -> dict[str, float]:
    """Resident memory of this process and of everything it started (Chrome and its helpers)."""
    me = psutil.Process()
    children = 0
    for child in me.children(recursive=True):
        try:
            children += child.memory_info().rss
        except psutil.Error:
            continue  # it exited while we were counting
    mb = 1024 * 1024
    return {
        "daemon_rss_mb": round(me.memory_info().rss / mb, 1),
        "children_rss_mb": round(children / mb, 1),
    }


def _summary(recipe) -> dict[str, Any]:
    return {
        "name": recipe.name,
        "description": recipe.description,
        "status": recipe.status,
        "session": recipe.session,
        "collect": recipe.collect,
        "uses_eval": recipe.uses_eval,
        "cache_ttl": recipe.cache_ttl,
        "params": {
            name: {
                "type": spec.type,
                "required": spec.required and spec.default is None,
                "default": spec.default,
                "description": spec.description,
            }
            for name, spec in recipe.params.items()
        },
    }


async def _stream_items(
    recipe: Recipe, run: Callable[[ItemSink | None], Awaitable[RunResult]]
) -> AsyncIterator[dict[str, Any]]:
    """Yield the items of one run as they are captured, then raise whatever the run raised.

    A `collect: first` run has one item: its result, with the hook already applied. Closing
    this generator early (the client went away) cancels the run, which frees its browser slot.
    """
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    def send(data: Any, meta: dict[str, Any]) -> None:
        queue.put_nowait({"data": data, "meta": meta})

    async def produce() -> None:
        try:
            if recipe.collect == "all":
                await run(send)
                return
            result = await run(None)
            send(
                result.data,
                {
                    "recipe": recipe.name,
                    "matched_url": result.meta.get("matched_url"),
                    "status": result.meta.get("status"),
                    "seq": 1,
                },
            )
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(produce())
    # If the client leaves first, nobody awaits the task; read its error so it is not reported
    # as "never retrieved".
    task.add_done_callback(lambda done: done.cancelled() or done.exception())
    try:
        while (item := await queue.get()) is not None:
            yield item
        await task  # raises what the run raised
    finally:
        task.cancel()


def create_app(
    config: Config,
    recipes: LoadedRecipes,
    *,
    pool: Pool | None = None,
    docs: bool = False,
    ui: bool = False,
    watch: bool = False,
) -> FastAPI:
    pool = pool or Pool(config)
    hooks = load_hooks(config.hooks_dir, recipes.recipes.values())
    reloader = RecipeReloader(config, recipes, hooks)
    cache = ResponseCache()
    singleflight = Singleflight()
    started_at = time.monotonic()

    def _reset_after_reload() -> None:
        cache._entries.clear()
        app.openapi_schema = None

    async def _watch_loop() -> None:
        while True:
            await asyncio.sleep(1.5)
            changed, _ = await asyncio.to_thread(reloader.reload_if_changed)
            if changed:
                _reset_after_reload()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await pool.start()
        watch_task = asyncio.create_task(_watch_loop()) if watch else None
        try:
            yield
        finally:
            if watch_task is not None:
                watch_task.cancel()
                await asyncio.gather(watch_task, return_exceptions=True)
            await pool.stop()

    # Docs and schema routes are off by default; opt in with `api-everything serve --docs`.
    app = FastAPI(
        title="Api-everything",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.pool = pool
    app.state.cache = cache
    app.state.reloader = reloader

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.url.path == "/healthz":
            return await call_next(request)
        token = config.token
        if token is None:
            if _request_host(request) not in LOOPBACK_HOSTS:
                return _error(
                    "bad_host",
                    "this server only answers requests addressed to localhost or 127.0.0.1",
                    403,
                )
        elif not (ui and request.url.path == "/ui") and not hmac.compare_digest(
            _bearer(request).encode(), token.get_secret_value().encode()
        ):
            return _error(
                "unauthorized",
                "missing or invalid API token",
                401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    if ui:

        @app.get("/ui", include_in_schema=False)
        async def playground_ui() -> HTMLResponse:
            return HTMLResponse(PLAYGROUND_HTML)

        @app.post("/v1/ui/probe", include_in_schema=False)
        async def probe_url_endpoint(request: Request):
            try:
                body = await request.json()
            except ValueError:
                return _error("invalid_params", "request body must be JSON", 400)
            url = str(body.get("url", "")).strip() if isinstance(body, dict) else ""
            if plain_origin(url) is None:
                return _error(
                    "invalid_params", "url must start with http:// or https://", 400
                )
            wait_ms = int(body.get("wait_ms", 2500)) if isinstance(body, dict) else 2500
            wait_ms = max(0, min(wait_ms, 10000))
            try:
                report = await probe_target(url, wait_ms=wait_ms)
            except PipelineError as exc:
                return _error("probe_failed", str(exc), 502)
            return report.to_dict()

        @app.post("/v1/ui/scaffold", include_in_schema=False)
        async def scaffold_from_ui(request: Request):
            if config.recipes_dir is None:
                return _error(
                    "config_error",
                    "recipes_dir is not configured; set recipes_dir in api-everything.yaml",
                    400,
                )
            try:
                body = await request.json()
            except ValueError:
                return _error("invalid_params", "request body must be JSON", 400)
            if not isinstance(body, dict):
                return _error("invalid_params", "request body must be a JSON object", 400)
            target = str(body.get("name", "")).strip()
            url = str(body.get("url", "")).strip()
            matcher = str(body.get("matcher", "")).strip() or None
            if not target or plain_origin(url) is None:
                return _error(
                    "invalid_params", "name (<site>.<endpoint>) and http(s) url are required", 400
                )
            try:
                path, saved = scaffold_recipe(
                    target,
                    out_dir=config.recipes_dir,
                    url=url,
                    url_regex=matcher,
                    overwrite=bool(body.get("overwrite", False)),
                )
            except PipelineError as exc:
                return _error("scaffold_failed", str(exc), 400)
            ok, problems = reloader.reload_now()
            if ok:
                _reset_after_reload()
            return {
                "recipe": saved.name,
                "path": str(path),
                "reloaded": ok,
                "problems": problems,
            }

    @app.post("/v1/reload")
    async def reload_endpoint():
        ok, problems = await asyncio.to_thread(reloader.reload_now)
        if ok:
            _reset_after_reload()
            return {"status": "reloaded", "count": len(recipes.recipes)}
        return _error("reload_failed", "; ".join(problems), 400)

    @app.get("/metrics")
    async def metrics() -> PlainTextResponse:
        snapshot = (
            pool.prometheus_metrics() if hasattr(pool, "prometheus_metrics") else pool.stats()
        )
        return PlainTextResponse(render_prometheus(snapshot), media_type=PROMETHEUS_CONTENT_TYPE)

    @app.get("/v1/recipes")
    async def list_recipes() -> dict[str, Any]:
        return {"recipes": [_summary(recipes.recipes[name]) for name in sorted(recipes.recipes)]}

    @app.get("/v1/recipes/{name}")
    async def get_recipe(name: str):
        recipe = recipes.recipes.get(name)
        if recipe is None:
            return _error("recipe_not_found", f"no recipe named {name!r}", 404)
        return recipe.model_dump(mode="json")

    @app.get("/v1/stats")
    async def stats():
        if config.token is None:
            return _error(
                "token_required",
                "stats are disabled until an API token is set (API_EVERYTHING_TOKEN)",
                403,
            )
        body = pool.stats()
        body["process"] = await asyncio.to_thread(_memory_mb)
        body["version"] = __version__
        body["uptime_seconds"] = round(time.monotonic() - started_at)
        return body

    @app.api_route("/v1/run/{name}", methods=["GET", "POST"], include_in_schema=False)
    async def run(name: str, request: Request):
        recipe = recipes.recipes.get(name)
        if recipe is None:
            return _error("recipe_not_found", f"no recipe named {name!r}", 404)

        started = time.perf_counter()
        params: dict[str, Any] = {}
        outcome, http_status, meta = "ok", 200, {}
        try:
            if recipe.profile_name and config.token is None:
                raise RunError(
                    "token_required",
                    "this recipe runs in a logged-in profile, so an API token must be set "
                    "(API_EVERYTHING_TOKEN) even on localhost",
                    http_status=403,
                    meta={"recipe": name},
                )
            params = await _collect_params(request)
            cache_key = None
            if recipe.cache_ttl > 0:
                bound = bind_params(recipe.params, params)
                cache_key = make_cache_key(
                    recipe.name, recipe.recipe_version, recipe.session, bound
                )
                bypass = "no-cache" in request.headers.get("cache-control", "").lower()
                if not bypass:
                    hit = cache.get(cache_key)
                    if hit is not None:
                        cached_data, cached_meta, age = hit
                        cached_meta["cached"] = True
                        cached_meta["cache_age_seconds"] = round(age, 2)
                        meta = cached_meta
                        outcome = "cache_hit"
                        response = JSONResponse({"data": cached_data, "meta": cached_meta})
                        log_run(
                            recipe=name,
                            session=recipe.session,
                            outcome=outcome,
                            http_status=200,
                            duration_ms=int((time.perf_counter() - started) * 1000),
                            site_status=meta.get("status"),
                            count=meta.get("count"),
                            params=params,
                        )
                        return response
            if cache_key is not None and not bypass:
                async def _run_and_cache():
                    res = await pool.run(
                        recipe,
                        params,
                        deadline_seconds=_parse_deadline(request),
                        hook=hooks.get(name),
                    )
                    cache.put(cache_key, res.data, res.meta, recipe.cache_ttl)
                    return res

                result, coalesced = await singleflight.run_coalesced(cache_key, _run_and_cache)
                meta = dict(result.meta)
                if coalesced:
                    meta["coalesced"] = True
                response = JSONResponse({"data": result.data, "meta": meta})
            else:
                result = await pool.run(
                    recipe,
                    params,
                    deadline_seconds=_parse_deadline(request),
                    hook=hooks.get(name),
                )
                if cache_key is not None:
                    cache.put(cache_key, result.data, result.meta, recipe.cache_ttl)
                meta = result.meta
                response = JSONResponse({"data": result.data, "meta": result.meta})
        except RunError as err:
            outcome, http_status, meta = err.code, err.http_status, err.meta
            response = _from_run_error(err)
        except Exception as exc:  # never leak details of an unexpected failure
            outcome, http_status = "internal_error", 500
            response = _error(
                "internal_error", f"unexpected {type(exc).__name__}", 500, {"recipe": name}
            )

        log_run(
            recipe=name,
            session=recipe.session,
            outcome=outcome,
            http_status=http_status,
            duration_ms=int((time.perf_counter() - started) * 1000),
            site_status=meta.get("status"),
            count=meta.get("count"),
            params=params,
        )
        return response

    @app.get("/v1/stream/{name}")
    async def stream_endpoint(name: str, request: Request):
        """`/v1/run` delivered item by item: same pool, limits, errors and run log.

        A failure before the first item is an ordinary HTTP error. After that the status has
        already been sent, so a failure arrives as a last line shaped like the error envelope.
        """
        recipe = recipes.recipes.get(name)
        if recipe is None:
            return _error("recipe_not_found", f"no recipe named {name!r}", 404)

        started = time.perf_counter()
        params: dict[str, Any] = {}
        fmt = "sse"

        def log(outcome: str, http_status: int, meta: Mapping[str, Any]) -> None:
            log_run(
                recipe=name,
                session=recipe.session,
                outcome=outcome,
                http_status=http_status,
                duration_ms=int((time.perf_counter() - started) * 1000),
                site_status=meta.get("status"),
                count=meta.get("seq"),
                params=params,
            )

        def line(payload: Mapping[str, Any]) -> str:
            text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
            return f"{text}\n" if fmt == "ndjson" else f"data: {text}\n\n"

        def failure(err: RunError) -> str:
            error = {"code": err.code, "message": err.message}
            return line({"error": error, "meta": err.meta})

        def unexpected(exc: Exception) -> RunError:  # never leak details
            return RunError(
                "internal_error",
                f"unexpected {type(exc).__name__}",
                http_status=500,
                meta={"recipe": name},
            )

        try:
            if recipe.profile_name and config.token is None:
                raise RunError(
                    "token_required",
                    "this recipe runs in a logged-in profile, so an API token must be set "
                    "(API_EVERYTHING_TOKEN) even on localhost",
                    http_status=403,
                    meta={"recipe": name},
                )
            params = await _collect_params(request)
            # `format` belongs to this endpoint, unless the recipe has a parameter by that name.
            if "format" not in recipe.params:
                wanted = str(params.pop("format", "sse")).lower()
                if wanted not in ("sse", "ndjson"):
                    raise RunError(
                        "invalid_params",
                        "format must be sse or ndjson",
                        http_status=400,
                        meta={"param": "format"},
                    )
                fmt = wanted
            hook = hooks.get(name)
            if hook is not None and recipe.collect == "all":
                raise RunError(
                    "not_streamable",
                    f"this recipe's hook needs the whole list; use /v1/run/{name}",
                    http_status=400,
                    meta={"recipe": name},
                )
            deadline = _parse_deadline(request)

            async def run_once(on_item: ItemSink | None) -> RunResult:
                extra = {} if on_item is None else {"on_item": on_item}
                return await pool.run(
                    recipe, params, deadline_seconds=deadline, hook=hook, **extra
                )

            # Wait for the first item before answering, so an early failure keeps its status.
            items = _stream_items(recipe, run_once)
            first = await anext(items)
            first_line = line(first)
        except Exception as exc:
            err = exc if isinstance(exc, RunError) else unexpected(exc)
            log(err.code, err.http_status, err.meta)
            return _from_run_error(err)

        async def body() -> AsyncIterator[str]:
            outcome, last = "client_disconnected", first["meta"]
            try:
                yield first_line
                try:
                    async for item in items:
                        last = item["meta"]
                        yield line(item)
                    outcome = "ok"
                except Exception as exc:
                    err = exc if isinstance(exc, RunError) else unexpected(exc)
                    outcome = err.code
                    yield failure(err)
            finally:
                log(outcome, 200, last)
                await items.aclose()

        media_type = "application/x-ndjson" if fmt == "ndjson" else "text/event-stream"
        return StreamingResponse(body(), media_type=media_type)

    if docs:

        def custom_openapi() -> dict[str, Any]:
            if app.openapi_schema is not None:
                return app.openapi_schema
            schema = get_openapi(
                title=app.title,
                version=app.version,
                routes=app.routes,
            )
            app.openapi_schema = enrich_openapi_schema(schema, recipes.recipes.values())
            return app.openapi_schema

        app.openapi = custom_openapi  # type: ignore[method-assign]

    return app
