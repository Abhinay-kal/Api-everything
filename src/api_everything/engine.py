"""The capture engine: run one recipe and return what the page itself received.

The engine only reads. It opens the page in a real browser context, performs the recipe's
actions, and listens for the responses that match, so the browser produces any token the
site needs. It never sends, alters or replays a request (the opt-in `eval` action is the one
exception, and it is refused unless the operator allows it).

Shape of a run, all inside one end-to-end deadline:

1. validate the caller's parameters and render the start URL;
2. open an isolated context and start performing actions in the background;
3. every response whose URL matches is read, size-checked and parsed as JSON;
4. the run ends when the first match arrives (`collect: first`), or when the actions are done
   and the page has been quiet for `settle_ms` (`collect: all`);
5. extraction and the optional hook reshape the result.

A caller of a `collect: all` run can also pass `on_item` to be handed each item as soon as it
is captured (this is how `/v1/stream` works). It is the same run with the same limits and
errors: if the run fails after some items were handed out, the error is still raised.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import re
import time
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Frame, Page, Response

from api_everything.config import LimitsConfig
from api_everything.driver import BrowserDriver, Lease
from api_everything.errors import RunError
from api_everything.hooks import Hook
from api_everything.recipe import Recipe, bind_params, render
from api_everything.recipe.actions import Action, Click, Eval, Goto, Scroll, Type, Wait
from api_everything.recipe.jsonpath import find_all
from api_everything.record import extract_graphql_operations

# How many distinct response paths a deadline error reports, so the message stays small and
# never carries query strings (which can hold personal search terms).
_SEEN_LIMIT = 20
# How often the waiting loop re-checks its end conditions when nothing has happened.
_TICK = 0.05

# Receives one shaped item and its metadata while a `collect: all` run is still working.
ItemSink = Callable[[Any, dict[str, Any]], None]

__all__ = [
    "Hook",
    "ItemSink",
    "RunError",
    "RunResult",
    "precheck",
    "run_recipe",
    "stream_recipe",
]


def _reject_constant(name: str) -> None:
    """Python's parser accepts NaN and Infinity, which JSON does not, and which would later
    make serialising the answer fail. A body containing them is not valid JSON."""
    raise ValueError(f"{name} is not valid JSON")


def parse_sse_events(body: bytes) -> list[Any]:
    """Parse JSON payloads from `text/event-stream` `data:` blocks, skipping `[DONE]`/pings."""
    text = body.decode("utf-8", errors="replace").replace("\r\n", "\n")
    events: list[Any] = []
    for block in text.split("\n\n"):
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("data:"):
                val = line[5:]
                if val.startswith(" "):
                    val = val[1:]
                data_lines.append(val)
        if not data_lines:
            continue
        payload = "\n".join(data_lines).strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            events.append(json.loads(payload, parse_constant=_reject_constant))
        except ValueError:
            continue
    return events


@dataclass
class RunResult:
    data: Any
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class _Match:
    url: str
    status: int
    data: Any


class _RunState:
    """Everything a run learns while the page is working, shared by its background tasks."""

    def __init__(
        self,
        recipe: Recipe,
        limits: LimitsConfig,
        *,
        stream_queue: asyncio.Queue[_Match | None] | None = None,
        on_match: Callable[[_Match], None] | None = None,
        cap: int = 1,
    ) -> None:
        self.recipe = recipe
        self.limits = limits
        self.cap = cap
        self.stream_queue = stream_queue
        self.on_match = on_match
        self.pattern = re.compile(recipe.matcher.url_regex)
        self.matches: dict[int, _Match] = {}  # keyed by arrival order
        self.rejected: list[tuple[str, int, str | None]] = []  # matched URL, status, retry-after
        self.seen_paths: list[str] = []
        self.seen_events: list[dict[str, Any]] = []
        self.logged_out = (
            re.compile(recipe.logged_out_url_regex) if recipe.logged_out_url_regex else None
        )
        self.landed_logged_out = False  # the page navigated to a "logged out" URL
        self.problem: RunError | None = None  # a hard error from a matched response
        self.drive_error: RunError | None = None  # the page or an action failed
        self.total_bytes = 0
        self.actions_done_at: float | None = None
        self.last_activity = time.perf_counter()
        self.changed = asyncio.Event()
        self._order = itertools.count()
        self._tasks: set[asyncio.Task[None]] = set()

    def _record_match(self, order: int, match: _Match) -> None:
        self.matches[order] = match
        if self.stream_queue is not None:
            self.stream_queue.put_nowait(match)
        if self.on_match is not None:
            self.on_match(match)

    def meta(self, **extra: Any) -> dict[str, Any]:
        return {"recipe": self.recipe.name, **extra}

    def pending(self) -> bool:
        return any(not task.done() for task in self._tasks)

    def cancel_tasks(self) -> list[asyncio.Task[None]]:
        for task in self._tasks:
            task.cancel()
        return list(self._tasks)

    def touch(self) -> None:
        self.last_activity = time.perf_counter()
        self.changed.set()

    def on_navigated(self, frame: Frame) -> None:
        """Called when any frame navigates; notes a main-frame visit to a logged-out URL."""
        if self.logged_out is not None and frame.parent_frame is None:
            if self.logged_out.search(frame.url) is not None:
                self.landed_logged_out = True
                self.touch()

    def login_required(self) -> RunError:
        profile = self.recipe.profile_name
        how = (
            f"sign in by running `api-everything login {profile}` (stop the daemon first)"
            if profile
            else "this recipe has no profile, so it cannot keep a login"
        )
        return RunError(
            "login_required",
            f"the site showed a logged-out page; {how}",
            http_status=401,
            meta=self.meta(profile=profile),
        )

    def on_response(self, response: Response) -> None:
        """Called by the browser for every response; starts reading the ones that match."""
        path = urlsplit(response.url).path
        if path not in self.seen_paths and len(self.seen_paths) < _SEEN_LIMIT:
            self.seen_paths.append(path)
        if len(self.seen_events) < _SEEN_LIMIT:
            self.seen_events.append(
                {
                    "method": response.request.method,
                    "status": response.status,
                    "path": path,
                    "content_type": response.headers.get("content-type", "").split(";")[0],
                }
            )
        if self.recipe.matcher.transport == "ws":
            return
        if self.pattern.search(response.url) is None:
            return
        if self.recipe.matcher.graphql_operation is not None:
            try:
                post_data = response.request.post_data
            except Exception:
                post_data = None
            ops = extract_graphql_operations(response.url, post_data)
            if self.recipe.matcher.graphql_operation not in ops:
                return
        task = asyncio.create_task(self._capture(next(self._order), response))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        self.touch()

    def on_websocket(self, ws: Any) -> None:
        """Attach frame listener when `matcher.transport == 'ws'` and the WS URL matches."""
        if self.pattern.search(ws.url) is None:
            return
        cap = self.limits.max_body_bytes

        def on_frame(payload: str | bytes) -> None:
            raw = payload.encode("utf-8") if isinstance(payload, str) else payload
            if len(raw) > cap or self.total_bytes + len(raw) > cap:
                return
            try:
                data = json.loads(raw, parse_constant=_reject_constant)
            except (UnicodeDecodeError, ValueError):
                return
            self.total_bytes += len(raw)
            self._record_match(next(self._order), _Match(ws.url, 200, data))
            self.touch()

        ws.on("framereceived", on_frame)

    async def _capture(self, order: int, response: Response) -> None:
        url, status = response.url, response.status
        try:
            if not self.recipe.matcher.accepts_status(status):
                self.rejected.append((url, status, response.headers.get("retry-after")))
                return
            cap = self.limits.max_body_bytes
            declared = response.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > cap:
                self._fail(self._too_large(url, status))
                return
            body = await response.body()
            self.total_bytes += len(body)
            if len(body) > cap or self.total_bytes > cap:
                self._fail(self._too_large(url, status))
                return
            if self.recipe.matcher.transport == "sse":
                events = parse_sse_events(body)
                if not events:
                    self._fail(
                        RunError(
                            "not_json",
                            "the SSE response had no valid JSON data events",
                            meta=self.meta(status=status, matched_url=url),
                        )
                    )
                    return
                for idx, ev in enumerate(events):
                    key = order if idx == 0 else next(self._order)
                    self._record_match(key, _Match(url, status, ev))
            else:
                try:
                    data = json.loads(body, parse_constant=_reject_constant)
                except ValueError:
                    self._fail(
                        RunError(
                            "not_json",
                            "the matched response is not valid JSON",
                            meta=self.meta(status=status, matched_url=url),
                        )
                    )
                    return
                self._record_match(order, _Match(url, status, data))
        except PlaywrightError:
            return  # the body is gone, usually because the page navigated away
        finally:
            self.touch()

    def _too_large(self, url: str, status: int) -> RunError:
        return RunError(
            "response_too_large",
            f"the matched response is larger than {self.limits.max_body_bytes} bytes; "
            "it is never truncated",
            meta=self.meta(status=status, matched_url=url),
        )

    def _fail(self, error: RunError) -> None:
        if self.problem is None:
            self.problem = error

    def upstream_error(self) -> RunError:
        url, status, retry_after = self.rejected[0]
        meta = self.meta(status=status, matched_url=url)
        if retry_after:
            meta["retry_after"] = retry_after
        return RunError(
            "upstream_error",
            f"the site answered {status} instead of an accepted status",
            meta=meta,
        )


def precheck(
    recipe: Recipe, params: Mapping[str, Any] | None, allow_eval: bool
) -> dict[str, str]:
    """Reject, before any waiting or browser work, what can be rejected without a browser.

    Bad parameters and a forbidden `eval` fail instantly and cost nothing: no queue place, no
    rate-limit token, no Chrome lease. Returns the validated parameter values as text.
    """
    values = bind_params(recipe.params, params or {})
    if recipe.uses_eval and not allow_eval:
        raise RunError(
            "eval_not_allowed",
            "this recipe uses the eval action, which is off unless allow_eval is true",
            http_status=403,
            meta={"recipe": recipe.name},
        )
    return values


@contextlib.asynccontextmanager
async def _use_lease(driver: BrowserDriver, lease: Lease | None) -> AsyncIterator[Lease]:
    """Use the lease the caller prepared, or open (and later release) one of our own."""
    if lease is not None:
        yield lease  # the caller owns it, usually a pre-warmed lease from the pool
    else:
        async with driver.lease() as own:
            yield own


def _dedupe_matches(ordered: list[_Match], dedupe_by: str | None) -> list[_Match]:
    if not dedupe_by:
        return ordered
    seen: set[str] = set()
    return [match for match in ordered if _first_sighting(match, dedupe_by, seen)]


def _first_sighting(match: _Match, dedupe_by: str, seen: set[str]) -> bool:
    """Remember what `dedupe_by` selects in this match; False if it was seen before."""
    keys = find_all(dedupe_by, match.data)
    marker = json.dumps(keys, sort_keys=True, default=str) if keys else str(id(match))
    if marker in seen:
        return False
    seen.add(marker)
    return True


def _item_sender(recipe: Recipe, cap: int, on_item: ItemSink) -> Callable[[_Match], None]:
    """Turn each new match into an item for the caller, deduplicated and capped like the
    final result. Items go out in the order their bodies finished arriving."""
    dedupe_by = recipe.paginate.dedupe_by if recipe.paginate else None
    seen: set[str] = set()
    sent = 0

    def send(match: _Match) -> None:
        nonlocal sent
        if sent >= cap or (dedupe_by and not _first_sighting(match, dedupe_by, seen)):
            return
        sent += 1
        meta = {
            "recipe": recipe.name,
            "matched_url": match.url,
            "status": match.status,
            "seq": sent,
        }
        on_item(_shape(recipe, match.data), meta)

    return send


async def run_recipe(
    driver: BrowserDriver,
    recipe: Recipe,
    params: Mapping[str, Any] | None = None,
    *,
    limits: LimitsConfig,
    deadline_seconds: float,
    allow_eval: bool = False,
    hook: Hook | None = None,
    action_timeout_seconds: float = 10.0,
    lease: Lease | None = None,
    debug_capture: bool = False,
    on_item: ItemSink | None = None,
) -> RunResult:
    started = time.perf_counter()
    values = precheck(recipe, params, allow_eval)

    start_url = render(recipe.url, values, url_encode=True)
    cap = min(recipe.max_count, limits.max_collect_count) if recipe.collect == "all" else 1
    # A `collect: first` run has exactly one item, and it is the result itself.
    send = None
    if on_item is not None and recipe.collect == "all":
        send = _item_sender(recipe, cap, on_item)
    state = _RunState(recipe, limits, on_match=send, cap=cap)

    def elapsed_ms() -> int:
        return int((time.perf_counter() - started) * 1000)

    try:
        async with asyncio.timeout(deadline_seconds):
            async with _use_lease(driver, lease) as active:
                page = active.page
                page.set_default_timeout(action_timeout_seconds * 1000)
                page.on("response", state.on_response)
                if recipe.matcher.transport == "ws":
                    page.on("websocket", state.on_websocket)
                page.on("framenavigated", state.on_navigated)
                driving = asyncio.create_task(_drive(page, state, start_url, values))
                try:
                    await _wait_for_outcome(state, cap)
                finally:
                    driving.cancel()
                    await asyncio.gather(driving, *state.cancel_tasks(), return_exceptions=True)

            ordered = [state.matches[key] for key in sorted(state.matches)]
            dedupe_by = recipe.paginate.dedupe_by if recipe.paginate else None
            ordered = _dedupe_matches(ordered, dedupe_by)[:cap]
            shaped = [_shape(recipe, match.data) for match in ordered]
            data = shaped[0] if recipe.collect == "first" else shaped
            if hook is not None:
                data = await _run_hook(recipe, hook, data, values)
    except TimeoutError:
        if state.landed_logged_out and not state.matches:
            raise state.login_required() from None
        if state.rejected and not state.matches:
            raise state.upstream_error() from None
        extra_meta = state.meta(duration_ms=elapsed_ms(), seen=list(state.seen_paths))
        if debug_capture:
            extra_meta["debug_capture"] = list(state.seen_events)
        raise RunError(
            "deadline_exceeded",
            f"no matching response within {deadline_seconds:g}s",
            http_status=504,
            meta=extra_meta,
        ) from None

    meta: dict[str, Any] = {
        "recipe": recipe.name,
        "matched_url": ordered[0].url,
        "status": ordered[0].status,
        "duration_ms": elapsed_ms(),
        "count": len(ordered),
    }
    if debug_capture:
        meta["debug_capture"] = list(state.seen_events)
    return RunResult(data=data, meta=meta)


async def stream_recipe(
    driver: BrowserDriver,
    recipe: Recipe,
    params: Mapping[str, Any] | None = None,
    *,
    limits: LimitsConfig,
    deadline_seconds: float,
    allow_eval: bool = False,
    action_timeout_seconds: float = 10.0,
) -> AsyncIterator[dict[str, Any]]:
    """Stream captured JSON frames live as they arrive (for `ws`, `sse`, or `http`)."""
    values = precheck(recipe, params, allow_eval)
    start_url = render(recipe.url, values, url_encode=True)
    cap = min(recipe.max_count, limits.max_collect_count) if recipe.collect == "all" else 1
    queue: asyncio.Queue[_Match | None] = asyncio.Queue()
    state = _RunState(recipe, limits, stream_queue=queue, cap=cap)

    async def _run_browser() -> None:
        try:
            async with asyncio.timeout(deadline_seconds):
                async with driver.lease() as active:
                    page = active.page
                    page.set_default_timeout(action_timeout_seconds * 1000)
                    page.on("response", state.on_response)
                    if recipe.matcher.transport == "ws":
                        page.on("websocket", state.on_websocket)
                    page.on("framenavigated", state.on_navigated)
                    driving = asyncio.create_task(_drive(page, state, start_url, values))
                    try:
                        await _wait_for_outcome(state, cap)
                    finally:
                        driving.cancel()
                        await asyncio.gather(
                            driving, *state.cancel_tasks(), return_exceptions=True
                        )
        except Exception:
            pass
        finally:
            await queue.put(None)

    runner = asyncio.create_task(_run_browser())
    seq = 0
    try:
        while seq < cap:
            item = await queue.get()
            if item is None:
                break
            seq += 1
            yield {
                "data": _shape(recipe, item.data),
                "meta": {
                    "recipe": recipe.name,
                    "matched_url": item.url,
                    "status": item.status,
                    "seq": seq,
                },
            }
    finally:
        runner.cancel()
        await asyncio.gather(runner, return_exceptions=True)


async def _wait_for_outcome(state: _RunState, cap: int) -> None:
    """Return when the run has what it needs; raise the right RunError if it cannot."""
    recipe = state.recipe
    settle = recipe.settle_ms / 1000
    while True:
        state.changed.clear()
        count = len(state.matches)
        if recipe.collect == "first" and count:
            return
        if state.problem is not None:
            raise state.problem
        if recipe.collect == "all" and count >= cap:
            return
        done_at = state.actions_done_at
        if done_at is not None and not state.pending():
            quiet = time.perf_counter() - max(done_at, state.last_activity)
            if quiet >= settle:
                if count:
                    return
                if state.landed_logged_out:
                    raise state.login_required()
                if state.drive_error is not None:
                    raise state.drive_error
                if state.rejected:
                    raise state.upstream_error()
        try:
            await asyncio.wait_for(state.changed.wait(), timeout=_TICK)
        except TimeoutError:
            pass


async def _drive(page: Page, state: _RunState, start_url: str, values: Mapping[str, str]) -> None:
    """Navigate, then perform the recipe's actions in order."""
    step = "goto"
    try:
        await page.goto(start_url, wait_until="commit")
        for index, action in enumerate(state.recipe.actions):
            step = f"actions[{index}] ({action.action})"
            await _perform(page, action, values)
        if state.recipe.paginate is not None:
            pag = state.recipe.paginate
            for page_idx in range(1, pag.max_pages):
                if len(state.matches) >= state.cap:
                    break
                if pag.next_selector:
                    step = f"paginate[{page_idx}] (click {pag.next_selector})"
                    loc = page.locator(render(pag.next_selector, values))
                    if await loc.count() == 0 or not await loc.first.is_visible():
                        break
                    await loc.first.click()
                    if pag.pause_ms:
                        await page.wait_for_timeout(pag.pause_ms)
                elif pag.param:
                    step = f"paginate[{page_idx}] ({pag.param}={pag.start + page_idx})"
                    page_values = dict(values)
                    page_values[pag.param] = str(pag.start + page_idx)
                    await page.goto(
                        render(state.recipe.url, page_values, url_encode=True),
                        wait_until="commit",
                    )
                    if pag.pause_ms:
                        await page.wait_for_timeout(pag.pause_ms)
    except PlaywrightError as exc:
        reason = str(exc).strip().splitlines()[0][:200] if str(exc).strip() else "failed"
        state.drive_error = RunError(
            "action_failed",
            f"{step} failed: {reason}",
            meta=state.meta(step=step),
        )
    finally:
        state.actions_done_at = time.perf_counter()
        state.changed.set()


async def _perform(page: Page, action: Action, values: Mapping[str, str]) -> None:
    if isinstance(action, Goto):
        await page.goto(render(action.url, values, url_encode=True), wait_until="commit")
    elif isinstance(action, Scroll):
        for _ in range(action.times):
            before = await page.evaluate("document.documentElement.scrollHeight")
            await page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            await page.wait_for_timeout(action.pause_ms)
            if action.until_end:
                after = await page.evaluate("document.documentElement.scrollHeight")
                if after == before:
                    break
    elif isinstance(action, Click):
        await page.click(render(action.selector, values))
    elif isinstance(action, Type):
        await page.fill(render(action.selector, values), render(action.text, values))
    elif isinstance(action, Wait):
        await page.wait_for_timeout(action.ms)
    elif isinstance(action, Eval):
        await page.evaluate(action.script)


def _shape(recipe: Recipe, data: Any) -> Any:
    """Apply `extract:`. Each extracted value is a list of everything the path selects."""
    if not recipe.extract:
        return data
    return {name: find_all(path, data) for name, path in recipe.extract.items()}


async def _run_hook(recipe: Recipe, hook: Hook, data: Any, values: Mapping[str, str]) -> Any:
    try:
        return await asyncio.to_thread(hook, data, values)
    except Exception as exc:
        raise RunError(
            "hook_failed",
            f"the hook raised {type(exc).__name__}",
            http_status=500,
            meta={"recipe": recipe.name},
        ) from None
