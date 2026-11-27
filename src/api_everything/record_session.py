"""Record mode, the browser part: capture, choose, verify by replay, write.

The flow of `api-everything record <url>`:
  1. open a visible browser on the page (a fresh one, or a new tab in a Chrome you started for
     an attached profile) and collect the JSON responses it receives;
  2. you browse, then say you are done;
  3. list the responses (structure only), you pick one and the parameters;
  4. build the recipe and replay it once in a fresh browser to prove it reproduces the capture;
  5. write it only if the replay passed (or `--keep-unverified`, as an experimental recipe).

The pure steps live in `record.py`. Everything that talks to a person or a browser is injectable
so it can be tested without either.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import threading
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from playwright.async_api import Page, Response

from api_everything.check import check_recipes
from api_everything.config import Config, ConfigError
from api_everything.driver import (
    BrowserDriver,
    BrowserNotInstalled,
    BrowserNotRunning,
    ChromeAttachDriver,
    shared_driver_class,
)
from api_everything.engine import run_recipe
from api_everything.record import (
    Candidate,
    RecordError,
    build_recipe,
    coalesce_actions,
    dedupe,
    describe_shape,
    extract_graphql_operations,
    pick_by_text,
    recipe_path,
    render_yaml,
    signature,
    signatures_match,
)

_ACTION_RECORDER_JS = """
(() => {
  if (window.__aeRecorderInstalled) return;
  window.__aeRecorderInstalled = true;
  function cssEscape(v) {
    return (window.CSS && CSS.escape) ? CSS.escape(v) : v.replace(/[^a-zA-Z0-9_-]/g, "\\\\$&");
  }
  function selectorFor(el) {
    if (!el || el.nodeType !== 1) return "";
    const testId = el.getAttribute("data-testid");
    if (testId) return `[data-testid="${testId.replace(/"/g, '\\\\"')}"]`;
    if (el.id) return "#" + cssEscape(el.id);
    const name = el.getAttribute("name");
    if (name) return `${el.tagName.toLowerCase()}[name="${name.replace(/"/g, '\\\\"')}"]`;
    const aria = el.getAttribute("aria-label");
    if (aria) return `${el.tagName.toLowerCase()}[aria-label="${aria.replace(/"/g, '\\\\"')}"]`;
    const parts = [];
    let cur = el;
    while (cur && cur.nodeType === 1 && parts.length < 4) {
      let seg = cur.tagName.toLowerCase();
      if (cur.parentElement) {
        const sibs = Array.from(cur.parentElement.children).filter(
          (c) => c.tagName === cur.tagName
        );
        if (sibs.length > 1) seg += `:nth-of-type(${sibs.indexOf(cur) + 1})`;
      }
      parts.unshift(seg);
      cur = cur.parentElement;
    }
    return parts.join(" > ");
  }
  document.addEventListener("click", (e) => {
    const t = e.target;
    const interactive = "a,button,input,select,textarea,[role=button]";
    const target = (t && t.closest) ? (t.closest(interactive) || t) : t;
    const sel = selectorFor(target);
    if (sel && window.__ae_record_action) {
      window.__ae_record_action({ action: "click", selector: sel });
    }
  }, true);
  document.addEventListener("input", (e) => {
    const el = e.target;
    if (!el || el.nodeType !== 1) return;
    if ((el.type || "").toLowerCase() === "password") return;
    const sel = selectorFor(el);
    if (sel && typeof el.value === "string" && window.__ae_record_action) {
      window.__ae_record_action({ action: "type", selector: sel, text: el.value });
    }
  }, true);
})();
"""

# A replay that has not produced its response by now is not going to (a person is waiting).
REPLAY_DEADLINE_SECONDS = 15.0

Ask = Callable[[str], Awaitable[str]]


async def ask_stdin(prompt: str) -> str:
    """Prompt on the terminal without a thread that can outlive Ctrl-C.

    `input()` in the default executor would keep the program alive until Enter after an
    interrupt. A daemon thread is abandoned when the program exits.
    """
    loop = asyncio.get_running_loop()
    future: asyncio.Future[str] = loop.create_future()

    def deliver(value: str | None, error: BaseException | None) -> None:
        if future.done():
            return
        if error is not None:
            future.set_exception(error)
        else:
            future.set_result(value or "")

    def read() -> None:
        try:
            line = input(prompt)
        except BaseException as exc:  # EOF or an interrupt: pass it to the waiting task
            loop.call_soon_threadsafe(deliver, None, exc)
        else:
            loop.call_soon_threadsafe(deliver, line, None)

    threading.Thread(target=read, daemon=True).start()
    return await future
Say = Callable[[str], None]
Browse = Callable[[Page], Awaitable[None]]


class _Reject(ValueError):
    pass


def _reject_constant(name: str) -> None:
    raise _Reject(f"{name} is not valid JSON")


class Collector:
    """Gathers the page's successful JSON responses. Bodies are read in the background."""

    def __init__(self, max_body_bytes: int) -> None:
        self._max = max_body_bytes
        self.found: list[Candidate] = []
        self._tasks: set[asyncio.Task[None]] = set()

    def on_response(self, response: Response) -> None:
        task = asyncio.ensure_future(self._read(response))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _read(self, response: Response) -> None:
        if not 200 <= response.status < 300:
            return
        path = urlsplit(response.url).path
        kind = response.headers.get("content-type", "")
        if "json" not in kind.lower() and not path.endswith(".json"):
            return
        try:
            body = await response.body()
            if len(body) > self._max:
                return
            data = json.loads(body, parse_constant=_reject_constant)
        except Exception:  # a redirect, a closed page, a body that is not JSON: not a candidate
            return
        try:
            post_data = response.request.post_data
        except Exception:
            post_data = None
        ops = extract_graphql_operations(response.url, post_data)
        graphql_op = ops[0] if len(ops) == 1 else None
        self.found.append(
            Candidate(
                response.url,
                response.status,
                len(body),
                describe_shape(data),
                data,
                graphql_operation=graphql_op,
            )
        )

    async def settle(self) -> None:
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)


@dataclass
class RecordOptions:
    url: str
    recipes_dir: Path | None
    name: str | None = None
    params: list[str] = field(default_factory=list)
    profile: str | None = None
    pick: int | None = None
    match: str | None = None
    seconds: float | None = None
    keep_unverified: bool = False
    force: bool = False
    record_actions: bool = True


@dataclass
class RecordResult:
    code: int  # 0 written, 1 replay failed and nothing written, 2 usage, 3 browser problem
    path: Path | None = None


def _candidate_lines(candidates: list[Candidate]) -> list[str]:
    lines = []
    for number, c in enumerate(candidates, start=1):
        parts = urlsplit(c.url)
        again = f" (x{c.seen})" if c.seen > 1 else ""
        gql = f" [graphql: {c.graphql_operation}]" if c.graphql_operation else ""
        lines.append(
            f"  {number}. {c.status} {c.size:>7} B  {parts.hostname}{parts.path}{again}{gql}\n"
            f"       {c.shape}"
        )
    return lines


async def _choose(
    candidates: list[Candidate], options: RecordOptions, ask: Ask, say: Say
) -> Candidate:
    if options.match is not None:
        return pick_by_text(candidates, options.match)
    if options.pick is not None:
        if not 1 <= options.pick <= len(candidates):
            raise RecordError(f"--pick must be between 1 and {len(candidates)}")
        return candidates[options.pick - 1]
    for _ in range(3):
        prompt = f"Which response is the data you want? (1-{len(candidates)}): "
        answer = (await ask(prompt)).strip()
        if answer.isdigit() and 1 <= int(answer) <= len(candidates):
            return candidates[int(answer) - 1]
        say("Please type one of the numbers above.")
    raise RecordError("no response was chosen")


async def _choose_params(options: RecordOptions, ask: Ask) -> list[str]:
    if options.params:
        return options.params
    keys = [k for k, _ in parse_qsl(urlsplit(options.url).query, keep_blank_values=True)]
    if not keys or options.pick is not None or options.match is not None:
        return []  # unattended runs only take parameters given as flags
    answer = await ask(
        f"Which parts of the page URL should callers be able to change? "
        f"({', '.join(keys)}; Enter for none): "
    )
    return [k.strip() for k in answer.split(",") if k.strip()]


def _drivers(
    config: Config, options: RecordOptions
) -> tuple[Callable[[], BrowserDriver], Callable[[], BrowserDriver]]:
    """(for watching: visible, for the replay check: headless), both on the right profile."""
    if options.profile:
        try:
            attach = config.profile_attach(options.profile)
        except ConfigError as exc:
            raise RecordError(str(exc)) from exc
        if attach is None:
            raise RecordError(
                f"profile {options.profile!r} is not set up to attach, and record needs the "
                f"Chrome you started with `api-everything chrome {options.profile}`. Add "
                f"`attach: http://127.0.0.1:9222` to it in your config file."
            )
        name, url = options.profile, attach.url

        def attached() -> BrowserDriver:
            return ChromeAttachDriver(url, name)

        return attached, attached
    cls = shared_driver_class(config.browser)
    return (lambda: cls(headless=False)), (lambda: cls(headless=True))


def _default_browse(options: RecordOptions, ask: Ask, say: Say) -> Browse:
    async def browse(page: Page) -> None:
        with contextlib.suppress(Exception):
            await page.bring_to_front()
        if options.seconds is not None:
            say(f"Recording for {options.seconds:g}s ...")
            await asyncio.sleep(options.seconds)
            return
        await ask(
            "Browse the page until the data you want has loaded, then come back here and "
            "press Enter: "
        )

    return browse


async def run_record(
    config: Config,
    options: RecordOptions,
    *,
    ask: Ask,
    say: Say,
    browse: Browse | None = None,
    watch_driver: Callable[[], BrowserDriver] | None = None,
    verify_driver: Callable[[], BrowserDriver] | None = None,
) -> RecordResult:
    try:
        return await _run(config, options, ask, say, browse, watch_driver, verify_driver)
    except RecordError as exc:
        say(f"error: {exc}")
        return RecordResult(2)
    except (BrowserNotInstalled, BrowserNotRunning) as exc:
        say(f"error: {exc}")
        return RecordResult(3)


async def _run(
    config: Config,
    options: RecordOptions,
    ask: Ask,
    say: Say,
    browse: Browse | None,
    watch_driver: Callable[[], BrowserDriver] | None,
    verify_driver: Callable[[], BrowserDriver] | None,
) -> RecordResult:
    if options.recipes_dir is None:
        raise RecordError(
            "no recipes folder: set `recipes_dir` in your config file or pass --recipes-dir"
        )
    watching, replaying = _drivers(config, options)
    watching = watch_driver or watching
    replaying = verify_driver or replaying
    browse = browse or _default_browse(options, ask, say)

    collector = Collector(config.limits.max_body_bytes)
    raw_actions: list[dict[str, str]] = []
    async with watching() as driver:
        lease = await driver.open_lease()
        try:
            lease.page.on("response", collector.on_response)
            if options.record_actions:
                await lease.page.expose_binding(
                    "__ae_record_action",
                    lambda _source, ev: raw_actions.append(ev) if isinstance(ev, dict) else None,
                )
                await lease.page.add_init_script(_ACTION_RECORDER_JS)
            with contextlib.suppress(Exception):  # a slow or odd page may still have data
                await lease.page.goto(options.url, wait_until="commit")
            await browse(lease.page)
            await collector.settle()
        finally:
            await driver.close_lease(lease)

    actions = coalesce_actions(raw_actions) if options.record_actions else []
    candidates = dedupe(collector.found)
    if not candidates:
        raise RecordError(
            "no JSON responses were seen. The page may need a click or typing first, "
            "or it may not load data as JSON."
        )
    say("\nJSON responses the page received (structure only, no values):")
    for line in _candidate_lines(candidates):
        say(line)
    chosen = await _choose(candidates, options, ask, say)
    params = await _choose_params(options, ask)

    recipe, doc = build_recipe(
        options.url,
        chosen,
        name=options.name,
        param_keys=params,
        profile=options.profile,
        actions=actions or None,
    )
    target = recipe_path(options.recipes_dir, recipe.name)
    if target.exists() and not options.force:
        raise RecordError(f"{target} already exists; pass --force to replace it")

    say(f"\nChecking that {recipe.name} reproduces the capture in a fresh browser ...")
    failure = await _replay(config, recipe, chosen, replaying)
    note = None
    if failure is not None:
        say(f"The replay did not reproduce the capture: {failure}")
        if not options.keep_unverified:
            say(
                "Nothing was written. Pages that need a click or typing before the data loads "
                "need hand-written `actions` for now; add --keep-unverified to save this "
                "recipe as experimental anyway."
            )
            return RecordResult(1)
        note = failure
        _, doc = build_recipe(
            options.url, chosen, name=options.name, param_keys=params,
            profile=options.profile, actions=actions or None, experimental_note=failure,
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_yaml(doc, note=note))
    label = "experimental (not verified)" if note else "verified"
    say(f"\nWrote {target} ({label}).")
    say(f"Next: `api-everything validate`, then `api-everything check {recipe.name}`.")
    return RecordResult(0, target)


async def _replay(
    config: Config, recipe, chosen: Candidate, replaying: Callable[[], BrowserDriver]
) -> str | None:
    """Run the recipe once with its own check values. None means it reproduced the capture.

    Passing the recipe's own check is not enough: the matcher is made from the URL path, so a
    page that calls one path several times would be captured as its FIRST response, which can be
    a different one from the response you picked. So the replayed data must also have the same
    structure as the picked response.
    """
    captured: dict[str, object] = {}
    async with replaying() as driver:

        async def run(candidate):
            result = await run_recipe(
                driver,
                candidate,
                candidate.check.params,
                limits=config.limits,
                deadline_seconds=REPLAY_DEADLINE_SECONDS,
                allow_eval=False,
            )
            captured["data"] = result.data
            return result

        (result,) = await check_recipes([recipe], run)
    if not result.ok:
        return result.detail
    if not signatures_match(signature(captured["data"]), chosen.structure):
        return (
            "the replay captured a different response from the one you picked. A recipe matches "
            "by URL path, and this page makes several calls to that path with different results"
        )
    return None
