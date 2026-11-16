"""Load and validate recipes from directories.

Layout: one folder per site, one file per endpoint. `recipes/reddit/search.yaml` is the
recipe `reddit.search`, and its `name:` must say so. Directories are read in order and a
later directory overrides an earlier one by name, so a user's own recipe replaces a bundled
one with the same name.

Loading is fail-fast: every problem in every file is collected and reported together, with
the file and field named, and the daemon refuses to start with a bad recipe.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import ValidationError

from api_everything.hooks import HookError, load_hook
from api_everything.recipe.schema import Recipe


def bundled_recipes_dir() -> Path:
    """The reference recipes shipped inside the package."""
    return Path(__file__).resolve().parents[1] / "recipes"


class RecipeLoadError(Exception):
    """One or more recipes are invalid. `problems` lists each one."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class LoadedRecipes:
    recipes: dict[str, Recipe] = field(default_factory=dict)
    sources: dict[str, Path] = field(default_factory=dict)


def _problems_from_validation(path: Path, exc: ValidationError) -> list[str]:
    problems = []
    for err in exc.errors():
        where = ".".join(str(part) for part in err["loc"]) or "recipe"
        problems.append(f"{path}: {where}: {err['msg']}")
    return problems


def _load_file(
    path: Path,
    site: str,
    *,
    allow_eval: bool,
    eval_in_profiles: Collection[str],
    hooks_dir: Path | None,
) -> tuple[Recipe | None, list[str]]:
    try:
        raw = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as exc:
        return None, [f"{path}: cannot read as YAML: {exc}"]
    if not isinstance(raw, dict):
        return None, [f"{path}: must contain a mapping at the top level"]
    try:
        recipe = Recipe.model_validate(raw)
    except ValidationError as exc:
        return None, _problems_from_validation(path, exc)

    problems: list[str] = []
    expected = f"{site}.{path.stem}"
    if recipe.name != expected:
        problems.append(f"{path}: name: is {recipe.name!r} but the file path says {expected!r}")
    if recipe.uses_eval and not allow_eval:
        problems.append(f"{path}: actions: uses eval, which needs allow_eval: true in the config")
    elif recipe.uses_eval and recipe.profile_name and recipe.name not in eval_in_profiles:
        problems.append(
            f"{path}: actions: uses eval in a logged-in profile, so {recipe.name!r} must also "
            "be listed under allow_eval_in_profiles in the config"
        )
    if recipe.hook is not None:
        try:
            load_hook(hooks_dir, recipe.hook)
        except HookError as exc:
            problems.append(f"{path}: hook: {exc}")
    return (None if problems else recipe), problems


class _Everything:
    """A collection every name is `in`: used where a per-recipe allow-list does not apply."""

    def __contains__(self, item: object) -> bool:
        return True


def load_recipe_file(
    path: Path, site: str, *, allow_eval: bool = True
) -> tuple[Recipe | None, list[str]]:
    """Validate ONE recipe file the way the loader does, for recipes that are not yet installed.

    Used by delivery to inspect incoming recipes. `eval` is allowed here because the caller
    decides what to do with it; hooks are not (no hooks directory), so a recipe naming one is
    reported as a problem.
    """
    return _load_file(
        path, site, allow_eval=allow_eval, eval_in_profiles=_Everything(), hooks_dir=None
    )


def load_recipes(
    *directories: Path | None,
    allow_eval: bool = False,
    eval_in_profiles: Collection[str] = (),
    hooks_dir: Path | None = None,
) -> LoadedRecipes:
    """Load every recipe under the given directories (later ones override earlier ones)."""
    loaded = LoadedRecipes()
    problems: list[str] = []
    for directory in directories:
        if directory is None:
            continue
        root = directory.expanduser()
        if not root.is_dir():
            problems.append(f"{root}: recipes directory does not exist")
            continue
        for site_dir in sorted(p for p in root.iterdir() if p.is_dir()):
            for path in sorted(site_dir.glob("*.yaml")):
                recipe, found = _load_file(
                    path,
                    site_dir.name,
                    allow_eval=allow_eval,
                    eval_in_profiles=eval_in_profiles,
                    hooks_dir=hooks_dir,
                )
                problems.extend(found)
                if recipe is not None:
                    loaded.recipes[recipe.name] = recipe
                    loaded.sources[recipe.name] = path
    if problems:
        raise RecipeLoadError(problems)
    return loaded
