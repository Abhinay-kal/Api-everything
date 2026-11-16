"""AI repair: when a recipe's live check fails because the site changed, draft a verified fix.

`api-everything repair NAME` works in this order, and stops at the first step that cannot go on:

 1. diagnose: run the recipe's own check once. Only "the site changed" failures are repaired
    (nothing matched, or the data has a different shape). A site that blocks you, a login that
    expired, a broken action or a browser problem are reported, never worked around;
 2. re-record: load the page again, headless, and collect every JSON response (structure only);
 3. draft: if exactly one response satisfies the recipe's old assertions, that is the answer and
    no AI is used. Otherwise one `claude -p` call with no tools picks the response and writes new
    assertions from the structure it is shown;
 4. guard: deterministic code decides what a draft may change. Only the matcher and the check's
    assertions may differ, the matcher is built from a response the page really sent (never typed
    by the model), and the site the browser opens cannot change;
 5. verify: the proposal is replayed live and must pass its own check and produce the structure of
    the response it targets;
 6. store: a verified proposal waits in `repairs_dir` until you `repair apply` it.

Nothing is applied by `draft`. `apply` shows a diff and installs only on approval, as a copy in
your own recipes folder, which wins over bundled and applied recipes.
"""

from __future__ import annotations

import asyncio
import copy
import difflib
import json
import re
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from playwright.async_api import Error as PlaywrightError

from api_everything.config import Config
from api_everything.delivery import (
    _atomic_write,
    _sha256,
    load_layers,
    origins_of,
    risk_flags,
)
from api_everything.driver import BrowserDriver, ChromeAttachDriver, shared_driver_class
from api_everything.engine import _perform, precheck, run_recipe
from api_everything.errors import RunError
from api_everything.recipe import Recipe
from api_everything.recipe.params import render
from api_everything.recipe.schema import RECIPE_NAME, Expectation
from api_everything.record import (
    _ID_LIKE_KEY,
    Candidate,
    dedupe,
    matcher_for,
    signature,
    signatures_match,
)
from api_everything.record_session import Collector
from api_everything.repair_ai import AIError, ask_claude

DIAGNOSE_DEADLINE_SECONDS = 30.0
RECORD_DEADLINE_SECONDS = 45.0
SETTLE_SECONDS = 4.0  # after the actions, for late requests
VERIFY_DEADLINE_SECONDS = 30.0
COOLDOWN = timedelta(hours=24)
MAX_CANDIDATES_SHOWN = 15
PROPOSAL = "proposal.yaml"
META = "meta.json"
FAILED = "failed.json"

_SAFE_KEY = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f‎‏‪-‮⁦-⁩]")

Say = Callable[[str], None]
AskAI = Callable[[str], Awaitable[dict[str, Any]]]


class RepairError(Exception):
    """Repair cannot continue. `code` is the exit status: 1 not repaired, 2 usage, 3 environment."""

    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


# --- 1. diagnose --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Diagnosis:
    kind: str  # healthy | no_match | shape | unrepairable
    detail: str


_UNREPAIRABLE = {
    "upstream_error": "the site refused the request ({detail}). Repair never tries to get around a "
    "block",
    "login_required": "the login has expired. Sign in again (`api-everything chrome NAME` or "
    "`login`); repair cannot do that for you",
    "action_failed": "an action of the recipe failed ({detail}). Repair sees only structure, not "
    "the page, so fix `actions` by hand",
    "browser_unavailable": "the browser could not be started ({detail})",
    "browser_not_installed": "the browser is not installed ({detail})",
    "browser_crashed": "the browser crashed ({detail})",
    "rate_limited": "the site is rate limiting this machine ({detail}); try again later",
    "response_too_large": "the response was too large ({detail})",
    "hook_failed": "the recipe's hook failed ({detail}); hooks are your own code",
    "eval_not_allowed": "the recipe uses eval, which repair will not run",
}
_REPAIRABLE = {"deadline_exceeded", "not_json"}


async def diagnose(config: Config, recipe: Recipe, driver: BrowserDriver) -> Diagnosis:
    """Run the recipe's check once and say what kind of failure it is."""
    try:
        result = await run_recipe(
            driver,
            recipe,
            recipe.check.params,
            limits=config.limits,
            deadline_seconds=DIAGNOSE_DEADLINE_SECONDS,
            allow_eval=False,
        )
    except RunError as exc:
        if exc.code in _REPAIRABLE:
            return Diagnosis("no_match", f"{exc.code}: {exc.message}")
        template = _UNREPAIRABLE.get(exc.code, "the run failed: {detail}")
        return Diagnosis("unrepairable", template.format(detail=f"{exc.code}: {exc.message}"))
    failures = [p for e in recipe.check.expect for p in e.failures(result.data)]
    if not failures:
        return Diagnosis("healthy", "the recipe's check passes")
    return Diagnosis("shape", "; ".join(failures))


# --- 2. re-record -------------------------------------------------------------------------------


async def re_record(
    config: Config, recipe: Recipe, driver: BrowserDriver, say: Say = lambda _: None
) -> list[Candidate]:
    """Replay the recipe's page and actions and collect every JSON response it triggers."""
    values = precheck(recipe, recipe.check.params, allow_eval=False)
    collector = Collector(config.limits.max_body_bytes)
    async with driver.lease() as lease:
        page = lease.page
        page.set_default_timeout(10_000)
        page.on("response", collector.on_response)
        try:
            async with asyncio.timeout(RECORD_DEADLINE_SECONDS):
                await page.goto(render(recipe.url, values, url_encode=True), wait_until="commit")
                for action in recipe.actions:
                    await _perform(page, action, values)
                await asyncio.sleep(SETTLE_SECONDS)
        except (PlaywrightError, TimeoutError) as exc:
            reason = str(exc).strip().splitlines()[0][:160] if str(exc).strip() else "timed out"
            raise RepairError(f"could not load the page again: {reason}") from exc
        await collector.settle()
    return dedupe(collector.found)


# --- 3. draft -----------------------------------------------------------------------------------


def satisfies_old_checks(recipe: Recipe, candidate: Candidate) -> bool:
    return all(not e.failures(candidate.data) for e in recipe.check.expect)


def render_structure(sig: Any) -> str:
    """A structure signature as text for a prompt: key names that look safe, no ids, no values."""
    if isinstance(sig, dict):
        parts, hidden = [], 0
        for key, value in sig.items():
            if not _SAFE_KEY.match(key) or _ID_LIKE_KEY.search(key):
                hidden += 1
                continue
            parts.append(f"{key}: {render_structure(value)}")
        if hidden:
            parts.append(f"(+{hidden} keys not shown)")
        return "{" + ", ".join(parts) + "}"
    if isinstance(sig, list):
        return "[" + (render_structure(sig[0]) if sig else "") + "]"
    return str(sig)


def _address(url: str) -> str:
    """Scheme, host and path with ids generalised; the query string (it can hold personal text)
    and anything odd in the path are left out."""
    parts = urlsplit(url)
    path = "/".join(
        "{id}" if _ID_LIKE_KEY.search(seg) or not _SAFE_KEY.match(seg or "x") else seg
        for seg in parts.path.split("/")
    )
    return f"{parts.scheme}://{_CONTROL.sub('', parts.netloc)}{path}"[:200]


def build_prompt(
    recipe_doc: dict[str, Any], diagnosis: Diagnosis, candidates: list[Candidate]
) -> str:
    shown = copy.deepcopy(recipe_doc)
    if isinstance(shown.get("check"), dict) and shown["check"].get("params"):
        shown["check"]["params"] = {k: "<sample hidden>" for k in shown["check"]["params"]}
    old = [
        f"- {e['path']}"
        + (f" ({e['type']})" if e.get("type") else "")
        + (", not empty" if e.get("non_empty") else "")
        for e in recipe_doc.get("check", {}).get("expect", [])
    ]
    lines = [
        f"{n}. {c.status} {_address(c.url)}  {render_structure(c.structure)}"
        for n, c in enumerate(candidates[:MAX_CANDIDATES_SHOWN], start=1)
    ]
    return (
        "A web-scraping recipe stopped working because the site changed. Pick the response that "
        "now carries the same data the recipe used to capture, and write assertions for it.\n\n"
        "<data>\n"
        f"Recipe (YAML, sample values hidden):\n{yaml.safe_dump(shown, sort_keys=False)}\n"
        f"Why its check failed: {_CONTROL.sub('', diagnosis.detail)[:300]}\n\n"
        "Its old assertions:\n" + "\n".join(old) + "\n\n"
        "Responses the page sends now (number, status, address, structure; values are never "
        "shown):\n" + "\n".join(lines) + "\n</data>\n\n"
        "Answer with: choice (the number of the response that carries the same data, or 0 if "
        "none does), expect (up to 6 assertions: a JSONPath `path` built only from key names "
        "shown above, a `type`, and `non_empty` for lists that should not be empty), and a "
        "one-sentence reason."
    )


@dataclass
class Draft:
    candidate: Candidate
    expect: list[dict[str, Any]]
    method: str  # deterministic | claude
    reason: str


def _check_answer(answer: dict[str, Any], candidates: list[Candidate]) -> Draft:
    """Turn a model answer into a Draft, or raise ValueError saying what is wrong with it."""
    choice = answer.get("choice")
    if not isinstance(choice, int) or isinstance(choice, bool):
        raise ValueError("choice must be an integer")
    if choice == 0:
        raise LookupError(str(answer.get("reason") or "no response carries the same data"))
    shown = candidates[:MAX_CANDIDATES_SHOWN]
    if not 1 <= choice <= len(shown):
        raise ValueError(f"choice must be 0 or between 1 and {len(shown)}")
    chosen = shown[choice - 1]
    raw = answer.get("expect")
    if not isinstance(raw, list) or not raw:
        raise ValueError("expect must list at least one assertion")
    expect: list[dict[str, Any]] = []
    for entry in raw[:6]:
        if not isinstance(entry, dict):
            raise ValueError("each assertion must be an object")
        try:
            checked = Expectation.model_validate(
                {k: v for k, v in entry.items() if k in ("path", "type", "non_empty")}
            )
        except Exception as exc:
            raise ValueError(f"invalid assertion {entry.get('path')!r}: {exc}") from exc
        problems = checked.failures(chosen.data)
        if problems:
            raise ValueError(f"assertion fails on the chosen response: {problems[0]}")
        expect.append(checked.model_dump(mode="json", exclude_defaults=True))
    return Draft(chosen, expect, "claude", str(answer.get("reason") or "").strip()[:300])


async def draft(
    recipe: Recipe,
    recipe_doc: dict[str, Any],
    diagnosis: Diagnosis,
    candidates: list[Candidate],
    *,
    ask_ai: AskAI | None,
    say: Say,
) -> Draft:
    """Deterministic first; one model call (plus one retry on a bad answer) only if ambiguous."""
    matching = [c for c in candidates if satisfies_old_checks(recipe, c)]
    if len(matching) == 1:
        say("Exactly one response satisfies the recipe's old assertions: no AI needed.")
        return Draft(matching[0], recipe_doc["check"]["expect"], "deterministic",
                     "the only response that satisfies the old assertions")
    if ask_ai is None:
        why = (
            f"{len(matching)} responses satisfy the old assertions"
            if matching
            else "no response satisfies the old assertions (the data changed shape)"
        )
        raise RepairError(f"cannot choose without AI: {why}. Drop --no-ai to let Claude try.")
    pool = matching if len(matching) > 1 else candidates
    count = len(pool[:MAX_CANDIDATES_SHOWN])
    say(f"Asking Claude to choose among {count} response{'s' if count != 1 else ''} "
        "(structure only, no tools) ...")
    prompt = build_prompt(recipe_doc, diagnosis, pool)
    feedback = ""
    for attempt in (1, 2):
        try:
            answer = await ask_ai(prompt + feedback)
        except AIError as exc:
            raise RepairError(str(exc), 3 if exc.environment else 1) from exc
        try:
            return _check_answer(answer, pool)
        except LookupError as exc:
            raise RepairError(f"Claude found no response with the same data: {exc}") from exc
        except ValueError as exc:
            if attempt == 2:
                raise RepairError(f"Claude's answer was not usable: {exc}") from exc
            feedback = f"\n\nYour previous answer was rejected: {exc}. Try again."
    raise AssertionError("unreachable")


# --- 4. guard -----------------------------------------------------------------------------------


def build_proposal(recipe_doc: dict[str, Any], chosen: Draft) -> dict[str, Any]:
    """The old recipe with only the matcher and the assertions replaced."""
    new = copy.deepcopy(recipe_doc)
    new["matcher"]["url_regex"] = matcher_for(chosen.candidate.url)
    new["check"]["expect"] = chosen.expect
    return new


def guard(old_doc: dict[str, Any], new_doc: dict[str, Any], old: Recipe, new: Recipe) -> None:
    """Refuse a proposal that changes anything a repair may not change."""
    for key in set(old_doc) | set(new_doc):
        if key in ("matcher", "check"):
            continue
        if old_doc.get(key) != new_doc.get(key):
            raise RepairError(f"the draft changed {key!r}, which repair never changes")
    old_matcher = {k: v for k, v in old_doc["matcher"].items() if k != "url_regex"}
    new_matcher = {k: v for k, v in new_doc["matcher"].items() if k != "url_regex"}
    if old_matcher != new_matcher:
        raise RepairError("the draft changed the matcher's other settings")
    if old_doc["check"].get("params") != new_doc["check"].get("params"):
        raise RepairError("the draft changed the check's sample parameters")
    if origins_of(old) != origins_of(new) or old.session != new.session or new.hook != old.hook:
        raise RepairError("the draft changed the site, session or hook, which repair never does")
    if new.uses_eval != old.uses_eval:
        raise RepairError("the draft changed the recipe's use of eval")


# --- 5. verify ----------------------------------------------------------------------------------


async def verify(
    config: Config, proposal: Recipe, chosen: Candidate, driver: BrowserDriver
) -> str | None:
    """Replay the proposal live. None means it passed and produced the targeted structure."""
    try:
        result = await run_recipe(
            driver,
            proposal,
            proposal.check.params,
            limits=config.limits,
            deadline_seconds=VERIFY_DEADLINE_SECONDS,
            allow_eval=False,
        )
    except RunError as exc:
        return f"{exc.code}: {exc.message}"
    failures = [p for e in proposal.check.expect for p in e.failures(result.data)]
    if failures:
        return "; ".join(failures)
    if not signatures_match(signature(result.data), chosen.structure):
        return (
            "the replay captured a different response from the one chosen: the page makes "
            "several calls to that path with different results, which a path matcher cannot "
            "tell apart"
        )
    return None


# --- 6. proposals on disk -----------------------------------------------------------------------


def _dir(config: Config, name: str) -> Path:
    if not RECIPE_NAME.match(name):
        raise RepairError(f"{name!r} is not a recipe name (expected site.endpoint)", 2)
    return config.repairs_dir.expanduser() / name


def _dump(doc: dict[str, Any]) -> str:
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100)


def semantic_diff(old_doc: dict[str, Any], new_doc: dict[str, Any], name: str) -> str:
    lines = difflib.unified_diff(
        _dump(old_doc).splitlines(), _dump(new_doc).splitlines(),
        f"current {name}", f"repaired {name}", lineterm="",
    )
    return "\n".join(lines)


def effective(config: Config, name: str) -> tuple[Recipe, dict[str, Any], str]:
    """The recipe a run would use (yours first), its YAML mapping and its source text."""
    layers = load_layers(config)
    for loaded in (layers.user, layers.baseline):
        if loaded is not None and name in loaded.recipes:
            text = loaded.sources[name].read_text(encoding="utf-8")
            return loaded.recipes[name], yaml.safe_load(text), text
    raise RepairError(f"no recipe named {name!r} is installed", 2)


@dataclass(frozen=True)
class Proposal:
    name: str
    created: datetime
    method: str
    reason: str
    old_sha256: str
    detail: str


def read_proposal(config: Config, name: str) -> Proposal | None:
    try:
        meta = json.loads((_dir(config, name) / META).read_text())
        return Proposal(
            name, datetime.fromisoformat(meta["created"]), meta["method"], meta["reason"],
            meta["old_sha256"], meta["failure"],
        )
    except (OSError, ValueError, KeyError):
        return None


def list_proposals(config: Config) -> list[Proposal]:
    root = config.repairs_dir.expanduser()
    found = [read_proposal(config, p.name) for p in sorted(root.iterdir())] if root.is_dir() else []
    return [p for p in found if p is not None]


def _write_proposal(
    config: Config, name: str, doc: dict[str, Any], old_text: str, diagnosis: Diagnosis,
    chosen: Draft, now: datetime,
) -> None:
    target = _dir(config, name)
    target.mkdir(parents=True, exist_ok=True)
    _atomic_write(target / PROPOSAL, _dump(doc))
    meta = {
        "created": now.isoformat(),
        "method": chosen.method,
        "reason": chosen.reason,
        "failure": diagnosis.detail[:500],
        "old_sha256": _sha256(old_text),
        "target": _address(chosen.candidate.url),
    }
    _atomic_write(target / META, json.dumps(meta, indent=2, sort_keys=True) + "\n")


def _failure_path(config: Config, name: str) -> Path:
    return _dir(config, name) / FAILED


def _record_failure(config: Config, name: str, reason: str, now: datetime) -> None:
    """Remember a failed attempt, so a persistent failure is not re-drafted on every run."""
    body = {"created": now.isoformat(), "reason": " ".join(reason.split())[:300]}
    target = _failure_path(config, name)
    target.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(target, json.dumps(body, indent=2, sort_keys=True) + "\n")


def _read_failure(config: Config, name: str) -> tuple[datetime, str] | None:
    try:
        body = json.loads(_failure_path(config, name).read_text())
        return datetime.fromisoformat(body["created"]), str(body["reason"])
    except (OSError, ValueError, KeyError):
        return None


def _check_cooldown(config: Config, name: str, now: datetime, force: bool) -> None:
    if force:
        return
    existing = read_proposal(config, name)
    if existing and now - existing.created < COOLDOWN:
        raise RepairError(
            f"a proposal for {name} was drafted {_ago(now - existing.created)} ago. Look at it "
            f"with `repair apply {name}` (or `repair discard {name}`), or pass --force."
        )
    failed = _read_failure(config, name)
    if failed and now - failed[0] < COOLDOWN:
        raise RepairError(
            f"the last attempt to repair {name} was {_ago(now - failed[0])} ago and failed "
            f"({failed[1]}). Trying again would likely fail the same way and spend another Claude "
            "call: wait, fix it by hand, or pass --force."
        )


# --- the commands -------------------------------------------------------------------------------


@dataclass
class DraftOptions:
    include_profiles: bool = False
    force: bool = False
    use_ai: bool = True
    model: str | None = None


def _driver_factory(config: Config, recipe: Recipe, options: DraftOptions):
    if recipe.profile_name is None:
        cls = shared_driver_class(config.browser)
        return lambda: cls(headless=True)
    if not options.include_profiles:
        raise RepairError(
            f"{recipe.name} runs as your logged-in account. Even key names can describe a private "
            "account, so repair skips it unless you pass --include-profiles.", 2,
        )
    attach = config.profile_attach(recipe.profile_name)
    if attach is None:
        raise RepairError(
            f"repairing {recipe.name} needs the Chrome you started with "
            f"`api-everything chrome {recipe.profile_name}` (an `attach:` profile in your config).",
            2,
        )
    name, url = recipe.profile_name, attach.url
    return lambda: ChromeAttachDriver(url, name)


async def draft_repair(
    config: Config,
    name: str,
    options: DraftOptions,
    *,
    say: Say,
    ask_ai: AskAI | None = None,
    driver_factory: Callable[[], BrowserDriver] | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    """Draft, verify and store a repair. Returns the exit code."""
    recipe, recipe_doc, old_text = effective(config, name)
    if recipe.hook or recipe.uses_eval:
        raise RepairError(f"{name} uses a hook or eval, which repair will not touch", 2)
    if recipe.extract or recipe.collect != "first":
        raise RepairError(
            f"{name} reshapes its result (`extract` or `collect: all`), so its assertions are not "
            "about the raw response that repair compares. Repair handles recipes that return one "
            "response as is; fix this one by hand.", 2,
        )
    now = clock()
    _check_cooldown(config, name, now, options.force)
    factory = driver_factory or _driver_factory(config, recipe, options)
    ai = None
    if options.use_ai:
        ai = ask_ai or (lambda prompt: ask_claude(prompt, model=options.model))

    say(f"Checking {name} ...")
    async with factory() as driver:
        diagnosis = await diagnose(config, recipe, driver)
        if diagnosis.kind == "healthy":
            say(f"{name} passes its check: nothing to repair.")
            return 0
        if diagnosis.kind == "unrepairable":
            raise RepairError(f"{name} cannot be repaired automatically: {diagnosis.detail}")
        say(f"It fails because the site changed: {diagnosis.detail}")
        try:
            say("Loading the page again to see what it sends now ...")
            candidates = await re_record(config, recipe, driver, say)
        except RepairError as exc:
            _remember(config, name, exc, now)
            raise
    try:
        await _finish(config, recipe, recipe_doc, old_text, name, diagnosis, candidates, ai,
                      factory, now, say)
    except RepairError as exc:
        _remember(config, name, exc, now)
        raise
    return 0


def _remember(config: Config, name: str, exc: RepairError, now: datetime) -> None:
    """Failures of the repair itself are remembered. Setup problems (exit 2 or 3: not logged in,
    no browser) are not: fixing them and retrying should work at once."""
    if exc.code == 1:
        _record_failure(config, name, str(exc), now)


async def _finish(
    config: Config, recipe: Recipe, recipe_doc: dict[str, Any], old_text: str, name: str,
    diagnosis: Diagnosis, candidates: list[Candidate], ai: AskAI | None,
    factory: Callable[[], BrowserDriver], now: datetime, say: Say,
) -> None:
    if not candidates:
        raise RepairError(
            "the page sent no JSON responses this time (it may need a click or typing, or the "
            "site is blocking this browser). Fix the recipe by hand."
        )
    chosen = await draft(recipe, recipe_doc, diagnosis, candidates, ask_ai=ai, say=say)
    new_doc = build_proposal(recipe_doc, chosen)
    try:
        new_recipe = Recipe.model_validate(new_doc)
    except Exception as exc:
        raise RepairError(f"the draft is not a valid recipe: {exc}") from exc
    guard(recipe_doc, new_doc, recipe, new_recipe)

    say("Replaying the proposal to check it works now ...")
    async with factory() as driver:
        problem = await verify(config, new_recipe, chosen.candidate, driver)
    if problem is not None:
        raise RepairError(f"the drafted fix did not verify, so nothing was saved: {problem}")

    _write_proposal(config, name, new_doc, old_text, diagnosis, chosen, now)
    _failure_path(config, name).unlink(missing_ok=True)  # a success clears an old failure
    say(f"\nVerified. A proposal for {name} is saved ({chosen.method}: {chosen.reason}).")
    say(semantic_diff(recipe_doc, new_doc, name))
    say(f"\nReview and install it with `api-everything repair apply {name}`.")


def _ago(delta: timedelta) -> str:
    hours = int(delta.total_seconds() // 3600)
    return f"{hours} hour(s)" if hours else f"{int(delta.total_seconds() // 60)} minute(s)"


def apply_proposal(
    config: Config,
    name: str,
    *,
    yes: bool,
    ask: Callable[[str], str],
    say: Say,
) -> int:
    """Show the diff and install the proposal as a copy in your recipes folder, if you approve."""
    proposal = read_proposal(config, name)
    if proposal is None:
        raise RepairError(f"there is no proposal for {name}; run `repair {name}` first", 2)
    if config.recipes_dir is None:
        raise RepairError(
            "no recipes folder to install into: set `recipes_dir` in your config or pass "
            "--recipes-dir", 2,
        )
    recipe, old_doc, old_text = effective(config, name)
    if _sha256(old_text) != proposal.old_sha256:
        raise RepairError(
            f"{name} changed since the proposal was drafted. Discard it and run `repair {name}` "
            "again.", 2,
        )
    try:
        text = (_dir(config, name) / PROPOSAL).read_text(encoding="utf-8")
        new_doc = yaml.safe_load(text)
        new_recipe = Recipe.model_validate(new_doc)
    except Exception as exc:  # a missing, edited or corrupt proposal file
        raise RepairError(
            f"the proposal for {name} is not a valid recipe ({type(exc).__name__}). Discard it "
            f"and run `repair {name}` again.", 2,
        ) from exc
    guard(old_doc, new_doc, recipe, new_recipe)  # again, in case the file was edited

    say(f"\n== {name}: proposed repair ({proposal.method}: {proposal.reason})")
    flags = risk_flags(new_recipe, recipe)
    for flag in flags:
        say(f"   ! {flag}")
    for line in semantic_diff(old_doc, new_doc, name).splitlines():
        say(f"   {line}")
    if any(line.lstrip().startswith("#") for line in old_text.splitlines()):
        say("   note: the file is rewritten from its data, so comments in the original are not "
            "kept (the old file is saved as .bak)")
    if flags:
        if yes:
            say("   skipped: needs your approval (" + "; ".join(flags) + ")")
            return 0
        approved = ask(f"Type {name} to apply it, or press Enter to skip: ").strip() == name
    else:
        approved = yes or ask("Apply this? [y/N]: ").strip().lower() in ("y", "yes")
    if not approved:
        say("   skipped")
        return 0

    site, endpoint = name.split(".", 1)
    target = config.recipes_dir.expanduser() / site / f"{endpoint}.yaml"
    if target.is_file():
        shutil.copyfile(target, target.with_name(target.name + ".bak"))
    _atomic_write(target, _dump(new_doc))
    shutil.rmtree(_dir(config, name), ignore_errors=True)
    say(f"\nInstalled {target}" + (" (the previous version is kept as .bak)." if target.with_name(
        target.name + ".bak").exists() else "."))
    say("Restart `api-everything serve` (and any MCP bridge) to use it, and run "
        f"`api-everything check {name}` to confirm.")
    return 0


def discard(config: Config, name: str, say: Say) -> int:
    if read_proposal(config, name) is None and _read_failure(config, name) is None:
        raise RepairError(f"there is no proposal for {name}", 2)
    shutil.rmtree(_dir(config, name), ignore_errors=True)
    say(f"Discarded the proposal (and any failed-attempt note) for {name}.")
    return 0


def show_list(config: Config, say: Say, clock: Callable[[], datetime] | None = None) -> int:
    now = (clock or (lambda: datetime.now(UTC)))()
    proposals = list_proposals(config)
    root = config.repairs_dir.expanduser()
    failed = []
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        if RECIPE_NAME.match(folder.name) and (found := _read_failure(config, folder.name)):
            failed.append((folder.name, *found))
    if not proposals and not failed:
        say("No proposals are waiting.")
        return 0
    for p in proposals:
        say(f"{p.name}  drafted {_ago(now - p.created)} ago  ({p.method}: {p.reason})")
    for name, when, reason in failed:
        say(f"{name}  last attempt failed {_ago(now - when)} ago  ({reason})")
    if proposals:
        say("Review one with `api-everything repair apply NAME`.")
    return 0


__all__ = [
    "DraftOptions",
    "RepairError",
    "apply_proposal",
    "discard",
    "draft_repair",
    "show_list",
]
