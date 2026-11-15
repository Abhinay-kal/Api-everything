"""Hooks: small local Python functions that reshape a run's final data.

A hook is a file `<hooks_dir>/<name>.py` that defines `transform(data, params)` and returns
the new data. It is pure post-processing: it gets the captured JSON and the run's parameters
and nothing else, so read-only capture still holds. Hooks are code the operator wrote and
keeps in their own directory; a recipe can only name one, never ship one.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from api_everything.recipe import Recipe

Hook = Callable[[Any, Mapping[str, str]], Any]


class HookError(Exception):
    """A hook named by a recipe cannot be used. The message says what to fix."""


def load_hook(hooks_dir: Path | None, name: str) -> Hook:
    if hooks_dir is None:
        raise HookError(f"uses hook {name!r} but no hooks_dir is configured")
    path = hooks_dir.expanduser() / f"{name}.py"
    if not path.is_file():
        raise HookError(f"hook {name!r} not found: expected the file {path}")
    spec = importlib.util.spec_from_file_location(f"api_everything_hooks.{name}", path)
    if spec is None or spec.loader is None:
        raise HookError(f"hook {name!r} could not be loaded from {path}")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise HookError(f"hook {name!r} failed to import: {type(exc).__name__}: {exc}") from exc
    transform = getattr(module, "transform", None)
    if not callable(transform):
        raise HookError(f"hook {name!r} must define a function transform(data, params)")
    return transform


def load_hooks(hooks_dir: Path | None, recipes: Iterable[Recipe]) -> dict[str, Hook]:
    """The hook for every recipe that names one, keyed by recipe name."""
    return {
        recipe.name: load_hook(hooks_dir, recipe.hook)
        for recipe in recipes
        if recipe.hook is not None
    }
