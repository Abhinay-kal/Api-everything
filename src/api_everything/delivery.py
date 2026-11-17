"""Recipe delivery: fetch shared recipes from git, show what would change, apply what you approve.

`api-everything recipes pull | diff | apply | remove`. Applied recipes live in `community_dir`,
a managed folder loaded between the bundled recipes and your own, so a recipe of yours with the
same name always wins and `apply` never edits your `recipes_dir`.

Trust model, plainly: a pulled recipe decides which pages your browser opens, and a logged-in
one does that as you. So nothing is applied without approval, risky changes need you to type the
recipe's name, recipes using `eval` are never applied, and recipes naming a hook are refused
(hooks are local code). Nothing here verifies who wrote a recipe: the protection is that you
chose the source and approved the diff.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import tempfile
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from api_everything.config import Config, RecipeSource
from api_everything.delivery_git import (
    DeliveryError,
    checkout_dir,
    display_url,
    head_commit,
    sync,
)
from api_everything.recipe import Recipe
from api_everything.recipe.loader import (
    LoadedRecipes,
    RecipeLoadError,
    bundled_recipes_dir,
    load_recipe_file,
    load_recipes,
)
from api_everything.recipe.schema import RECIPE_NAME

MAX_FILE_BYTES = 64 * 1024
MAX_FILES = 500
LOCK_NAME = ".lock.json"
SHOWN_LINES = 120

Ask = Callable[[str], str]
Say = Callable[[str], None]


# --- what is in a source ---------------------------------------------------------------------


@dataclass(frozen=True)
class Incoming:
    """One recipe file found in a source. `text` is exactly what would be written."""

    name: str
    text: str
    recipe: Recipe | None
    problem: str | None  # why it is refused, if it is
    source: str


def inspect_checkout(root: Path, source_label: str) -> list[Incoming]:
    """Every `recipes/<site>/<endpoint>.yaml` in a checkout, validated. Nothing is executed."""
    base = root / "recipes"
    if not base.is_dir():
        raise DeliveryError(f"{source_label} has no recipes/ folder")
    found: list[Incoming] = []
    paths: list[Path] = []
    for site_dir in sorted(base.iterdir()):
        if site_dir.is_dir() and not site_dir.is_symlink():
            paths.extend(sorted(site_dir.glob("*.yaml")))
    if len(paths) > MAX_FILES:
        raise DeliveryError(f"{source_label} has more than {MAX_FILES} recipe files")
    for path in paths:
        site = path.parent.name
        name = f"{site}.{path.stem}"
        found.append(_inspect_file(path, site, name, source_label))
    return found


def _has_hidden_characters(text: str) -> bool:
    """Control characters (other than newline, tab) or invisible formatting such as bidi marks."""
    return any(
        unicodedata.category(c) in ("Cc", "Cf") and c not in "\n\t\r" for c in text
    )


def _clean(text: str) -> str:
    """Make text from a repository safe to print: no terminal escapes, no text-direction tricks."""
    return "".join(
        "?" if unicodedata.category(c) in ("Cc", "Cf") and c not in "\n\t" else c for c in text
    )


def _refuse(name: str, source: str, problem: str, text: str = "") -> Incoming:
    # `name` comes from a path in the repository and `problem` may quote its content.
    return Incoming(_clean(name), text, None, _clean(problem), source)


def _inspect_file(path: Path, site: str, name: str, source: str) -> Incoming:
    if path.is_symlink():
        return _refuse(name, source, "is a symbolic link; links are never followed")
    try:
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            return _refuse(name, source, f"is {size} bytes; the limit is {MAX_FILE_BYTES}")
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return _refuse(name, source, f"cannot be read as text ({type(exc).__name__})")
    if _has_hidden_characters(text):  # before parsing: hostile text is never even loaded
        return _refuse(name, source, "contains control or text-direction characters")
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError:
        return _refuse(name, source, "is not valid YAML", text)
    if isinstance(raw, dict) and raw.get("hook") is not None:
        why = "names a hook; hooks are local code and are never delivered"
        return _refuse(name, source, why, text)
    # Validate the very text that would be written, in a scratch folder, with the real loader.
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / site / path.name
        copy.parent.mkdir()
        copy.write_text(text, encoding="utf-8")
        recipe, problems = load_recipe_file(copy, site, allow_eval=True)
    if recipe is None:
        prefix = f"{copy}: "
        detail = "; ".join(p.removeprefix(prefix) for p in problems)
        return _refuse(name, source, f"is not a valid recipe: {detail}", text)
    odd = unusual_url(recipe)
    if odd is not None:
        return _refuse(
            name, source,
            "has a URL whose host part is not a plain scheme://host[:port] "
            f"(browsers and programs can read it differently): {_clean(odd)}",
            text,
        )
    return Incoming(recipe.name, text, recipe, None, source)


# --- comparing with what is installed --------------------------------------------------------


# A plain ASCII `scheme://host[:port]`. Browsers read `\` as `/` and `user@host` as a login, so
# `https://evil.example\@shop.example.com/x` goes to evil.example in Chrome while Python's URL
# parser reports shop.example.com. Anything that is not this plain shape is refused.
_ORIGIN = re.compile(
    r"^(https?)://([A-Za-z0-9.-]+|\[[0-9A-Fa-f:.]+\])(?::(\d{1,5}))?(?:[/?#]|$)"
)


def origin_of(url: str) -> str | None:
    """`scheme://host[:port]` for a plain URL, or None when the authority is unusual."""
    match = _ORIGIN.match(url)
    if match is None:
        return None
    scheme, host, port = match.groups()
    return f"{scheme}://{host.lower()}" + (f":{port}" if port else "")


def urls_of(recipe: Recipe) -> list[str]:
    urls = [recipe.url]
    for action in recipe.actions:
        url = getattr(action, "url", None)
        if url:
            urls.append(url)
    return urls


def unusual_url(recipe: Recipe) -> str | None:
    """The first URL in the recipe whose host part is not a plain scheme://host[:port]."""
    for url in urls_of(recipe):
        if origin_of(url) is None:
            return url
    return None


def origins_of(recipe: Recipe) -> set[str]:
    return {o for o in (origin_of(u) for u in urls_of(recipe)) if o}


def _actions_of(recipe: Recipe | None) -> list[Any]:
    return [a.model_dump(mode="json") for a in recipe.actions] if recipe else []


def risk_flags(new: Recipe, old: Recipe | None, *, edited_locally: bool = False) -> list[str]:
    """Why a change needs the recipe's name typed, not just a yes. Empty means it is routine."""
    flags: list[str] = []
    new_origins = sorted(origins_of(new) - (origins_of(old) if old else set()))
    if new_origins:
        flags.append(f"opens a site it did not before: {', '.join(new_origins)}")
    # Any change to a logged-in recipe is not routine: it runs as the user's account.
    if new.session != "none" or (old is not None and old.session != "none"):
        flags.append(f"runs as your logged-in account ({new.session})")
    if new.actions and _actions_of(new) != _actions_of(old):
        flags.append("adds or changes actions (clicks, typing, navigation)")
    if edited_locally:
        flags.append("replaces a copy you edited by hand")
    return flags


@dataclass
class Change:
    incoming: Incoming
    kind: str  # new | changed | unchanged | rejected | blocked
    flags: list[str] = field(default_factory=list)
    diff: str = ""
    shadowed: bool = False  # you have your own recipe with this name, which wins

    @property
    def name(self) -> str:
        return self.incoming.name


def _same_recipe(a: str, b: str) -> bool:
    try:
        return yaml.safe_load(a) == yaml.safe_load(b)
    except yaml.YAMLError:
        return False


def unified_diff(old: str, new: str, name: str) -> str:
    lines = difflib.unified_diff(
        old.splitlines(), new.splitlines(), f"installed {name}", f"incoming {name}", lineterm=""
    )
    return "\n".join(lines)


@dataclass
class Layers:
    baseline: LoadedRecipes  # bundled + applied: what `apply` would replace
    user: LoadedRecipes | None  # your own recipes, which override both
    lock: dict[str, Any]


def load_layers(config: Config) -> Layers:
    community = config.community_dir.expanduser()
    dirs: list[Path | None] = [bundled_recipes_dir()]
    if community.is_dir():
        dirs.append(community)
    try:
        # The configured hooks folder is needed, or any of your recipes that names a hook
        # would make every comparison fail as "invalid".
        common: dict[str, Any] = {
            "allow_eval": True, "eval_in_profiles": _Any(), "hooks_dir": config.hooks_dir,
        }
        baseline = load_recipes(*dirs, **common)
        user = (
            load_recipes(config.recipes_dir, **common)
            if config.recipes_dir and config.recipes_dir.expanduser().is_dir()
            else None
        )
    except RecipeLoadError as exc:
        raise DeliveryError(
            "an installed recipe is invalid, so nothing can be compared:\n  "
            + "\n  ".join(exc.problems)
            + "\nFix it, or run `api-everything recipes remove NAME` for an applied one."
        ) from exc
    return Layers(baseline, user, read_lock(config))


class _Any:
    def __contains__(self, item: object) -> bool:
        return True


def classify(incoming: Incoming, layers: Layers, config: Config) -> Change:
    if incoming.problem is not None or incoming.recipe is None:
        return Change(incoming, "rejected")
    recipe = incoming.recipe
    shadowed = bool(layers.user and recipe.name in layers.user.recipes)
    if recipe.uses_eval:
        return Change(incoming, "blocked", shadowed=shadowed)
    old = layers.baseline.recipes.get(recipe.name)
    old_text = layers.baseline.sources[recipe.name].read_text() if old else None
    if old is not None and old_text is not None and _same_recipe(old_text, incoming.text):
        return Change(incoming, "unchanged", shadowed=shadowed)
    applied = _applied_path(config, recipe.name)
    recorded = layers.lock.get("recipes", {}).get(recipe.name, {}).get("sha256")
    edited = bool(
        applied.is_file()
        and recorded is not None
        and _sha256(applied.read_text(encoding="utf-8")) != recorded
    )
    flags = risk_flags(recipe, old, edited_locally=edited)
    diff = unified_diff(old_text, incoming.text, recipe.name) if old_text is not None else ""
    return Change(incoming, "new" if old is None else "changed", flags, diff, shadowed)


# --- the lock file ---------------------------------------------------------------------------


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _lock_path(config: Config) -> Path:
    return config.community_dir.expanduser() / LOCK_NAME


def read_lock(config: Config) -> dict[str, Any]:
    try:
        data = json.loads(_lock_path(config).read_text())
    except (OSError, ValueError):
        return {"version": 1, "sources": {}, "recipes": {}}
    if not isinstance(data, dict):
        return {"version": 1, "sources": {}, "recipes": {}}
    data.setdefault("sources", {})
    data.setdefault("recipes", {})
    return data


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_lock(config: Config, lock: dict[str, Any]) -> None:
    _atomic_write(_lock_path(config), json.dumps(lock, indent=2, sort_keys=True) + "\n")


def _applied_path(config: Config, name: str) -> Path:
    site, endpoint = name.split(".", 1)
    return config.community_dir.expanduser() / site / f"{endpoint}.yaml"


# --- reading what pull fetched ---------------------------------------------------------------


def _incoming(config: Config) -> list[tuple[RecipeSource, str, list[Incoming]]]:
    """Inspect every configured source's cached checkout (run `pull` first)."""
    if not config.recipe_sources:
        raise DeliveryError("no recipe sources are configured (recipe_sources is empty)")
    out = []
    for source in config.recipe_sources:
        root = checkout_dir(source, config.sources_dir)
        if not (root / ".git").is_dir():
            raise DeliveryError(
                f"{display_url(source.git)} has not been pulled yet: "
                "run `api-everything recipes pull`"
            )
        out.append((source, head_commit(root), inspect_checkout(root, display_url(source.git))))
    return out


def _all_changes(config: Config) -> tuple[list[Change], dict[str, str]]:
    layers = load_layers(config)
    changes: list[Change] = []
    commits: dict[str, str] = {}
    seen: dict[str, str] = {}
    for source, commit, incoming in _incoming(config):
        label = display_url(source.git)
        commits[label] = commit
        for item in incoming:
            if item.name in seen:
                why = f"is also provided by {seen[item.name]}"
                changes.append(Change(Incoming(item.name, item.text, None, why, label), "rejected"))
                continue
            seen[item.name] = label
            changes.append(classify(item, layers, config))
    return changes, commits


# --- the commands ----------------------------------------------------------------------------


def _summary(changes: list[Change]) -> str:
    counts = {k: sum(1 for c in changes if c.kind == k) for k in
              ("new", "changed", "unchanged", "blocked", "rejected")}
    return (
        f"{counts['new']} new, {counts['changed']} changed, {counts['unchanged']} unchanged, "
        f"{counts['blocked']} not applicable (eval), {counts['rejected']} refused"
    )


def pull(config: Config, say: Say) -> int:
    """Fetch every source. Read-only for everything you use: nothing is applied."""
    if not config.recipe_sources:
        raise DeliveryError("no recipe sources are configured (recipe_sources is empty)")
    lock = read_lock(config)
    for source in config.recipe_sources:
        label = display_url(source.git)
        say(f"Fetching {label} ({source.ref}) ...")
        _, commit = sync(source, config.sources_dir)
        lock["sources"][label] = {"ref": source.ref, "commit": commit}
        say(f"  at commit {commit[:12]}")
    write_lock(config, lock)
    changes, _ = _all_changes(config)
    say(f"Found: {_summary(changes)}.")
    if any(c.kind in ("new", "changed") for c in changes):
        say("Run `api-everything recipes diff` to see them, then `recipes apply`.")
    return 0


def _show(change: Change, say: Say, *, full: bool) -> None:
    """Print a change. `apply` always shows every line: approval must cover what is written."""
    tag = " (your own recipe of this name takes priority)" if change.shadowed else ""
    say(f"\n== {change.name}: {change.kind}{tag}")
    for flag in change.flags:
        say(f"   ! {flag}")
    body = change.diff if change.kind == "changed" else change.incoming.text
    lines = body.splitlines()
    for line in lines if full else lines[:SHOWN_LINES]:
        say(f"   {line}")
    if not full and len(lines) > SHOWN_LINES:
        say(f"   ... {len(lines) - SHOWN_LINES} more lines (`apply` shows every line)")


def _report_others(changes: list[Change], say: Say) -> None:
    for c in changes:
        if c.kind == "blocked":
            say(
                f"\n{c.name}: uses eval (custom JavaScript), so it is never applied by this "
                "command. Copy it into your own recipes by hand if you trust it."
            )
        elif c.kind == "rejected":
            say(f"\n{c.name}: refused, {c.incoming.problem}")


def diff(config: Config, names: list[str], say: Say) -> int:
    changes, _ = _all_changes(config)
    wanted = _select(changes, names)
    shown = [c for c in wanted if c.kind in ("new", "changed")]
    for change in shown:
        _show(change, say, full=False)
    _report_others([c for c in wanted if c.kind in ("blocked", "rejected")], say)
    say(f"\n{_summary(wanted)}.")
    return 0


def _select(changes: list[Change], names: list[str]) -> list[Change]:
    if not names:
        return changes
    known = {c.name for c in changes}
    missing = [n for n in names if n not in known]
    if missing:
        raise DeliveryError(f"the sources have no recipe named {', '.join(missing)}")
    return [c for c in changes if c.name in names]


def apply(config: Config, names: list[str], *, yes: bool, ask: Ask, say: Say) -> int:
    changes, commits = _all_changes(config)
    wanted = _select(changes, names)
    lock = read_lock(config)
    applied: list[str] = []
    for change in (c for c in wanted if c.kind in ("new", "changed")):
        _show(change, say, full=True)
        if change.flags:
            if yes:
                say(f"   skipped: needs your approval ({'; '.join(change.flags)})")
                continue
            answer = ask(f"Type {change.name} to apply it, or press Enter to skip: ").strip()
            approved = answer == change.name
        else:
            approved = yes or ask("Apply this? [y/N]: ").strip().lower() in ("y", "yes")
        if not approved:
            say("   skipped")
            continue
        _write_applied(config, lock, change, commits)
        write_lock(config, lock)  # per recipe: an interrupt leaves no applied file unrecorded
        applied.append(change.name)
        say(f"   applied to {_applied_path(config, change.name)}")
    _report_others([c for c in wanted if c.kind in ("blocked", "rejected")], say)
    if applied:
        say(
            f"\nApplied {len(applied)} recipe(s): {', '.join(applied)}.\n"
            "Restart `api-everything serve` (and any MCP bridge) to load them, and run "
            f"`api-everything check {' '.join(applied)}` to try them."
        )
    else:
        say("\nNothing was applied.")
    return 0


def _write_applied(
    config: Config, lock: dict[str, Any], change: Change, commits: dict[str, str]
) -> None:
    text = change.incoming.text
    _atomic_write(_applied_path(config, change.name), text)
    lock["recipes"][change.name] = {
        "sha256": _sha256(text),
        "source": change.incoming.source,
        "commit": commits.get(change.incoming.source, ""),
    }


def remove(config: Config, name: str, say: Say) -> int:
    if not RECIPE_NAME.match(name):
        raise DeliveryError(f"{name!r} is not a recipe name (expected site.endpoint)")
    path = _applied_path(config, name)
    lock = read_lock(config)
    if not path.is_file():
        raise DeliveryError(f"{name} was not applied from a source (nothing in {path.parent})")
    path.unlink()
    with_site = path.parent
    if with_site.is_dir() and not any(with_site.iterdir()):
        with_site.rmdir()
    lock["recipes"].pop(name, None)
    write_lock(config, lock)
    say(f"Removed {name} from the applied recipes.")
    if name in load_recipes(bundled_recipes_dir()).recipes:
        say("The bundled version of it is active again after a restart.")
    return 0
