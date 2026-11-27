"""Hot-reload support for recipes and hooks without restarting the daemon."""

from __future__ import annotations

import logging
from pathlib import Path

from api_everything.config import Config
from api_everything.hooks import Hook, HookError, load_hooks
from api_everything.recipe.loader import (
    LoadedRecipes,
    RecipeLoadError,
    bundled_recipes_dir,
    load_recipes,
)

logger = logging.getLogger("api_everything.reloader")


def _directory_snapshot(
    directories: list[Path | None], hooks_dir: Path | None
) -> tuple[tuple[str, int], ...]:
    items: list[tuple[str, int]] = []
    for base in directories:
        if base is None or not base.exists():
            continue
        for path in sorted(base.rglob("*.y*ml")):
            try:
                items.append((str(path), path.stat().st_mtime_ns))
            except OSError:
                continue
    if hooks_dir is not None and hooks_dir.exists():
        for path in sorted(hooks_dir.glob("*.py")):
            try:
                items.append((str(path), path.stat().st_mtime_ns))
            except OSError:
                continue
    return tuple(items)


class RecipeReloader:
    """Watches recipe and hook directories by mtime and reloads atomically."""

    def __init__(
        self,
        config: Config,
        loaded: LoadedRecipes,
        hooks: dict[str, Hook],
    ) -> None:
        self._config = config
        self.loaded = loaded
        self.hooks = hooks
        self._dirs = [bundled_recipes_dir(), config.community_dir, config.recipes_dir]
        self._last_snapshot = _directory_snapshot(self._dirs, config.hooks_dir)

    def reload_now(self) -> tuple[bool, list[str]]:
        """Reload all configured recipe layers and hooks, keeping prior state on error."""
        dirs = [d if (d is not None and d.exists()) else None for d in self._dirs]
        try:
            fresh = load_recipes(
                *dirs,
                allow_eval=self._config.allow_eval,
                eval_in_profiles=self._config.allow_eval_in_profiles,
                hooks_dir=self._config.hooks_dir,
            )
            fresh_hooks = load_hooks(self._config.hooks_dir, fresh.recipes.values())
        except (RecipeLoadError, HookError) as exc:
            problems = exc.problems if isinstance(exc, RecipeLoadError) else [str(exc)]
            logger.warning("recipe reload skipped due to validation error: %s", problems[0])
            return False, problems

        self.loaded.recipes.clear()
        self.loaded.recipes.update(fresh.recipes)
        self.loaded.sources.clear()
        self.loaded.sources.update(fresh.sources)
        self.hooks.clear()
        self.hooks.update(fresh_hooks)
        self._last_snapshot = _directory_snapshot(self._dirs, self._config.hooks_dir)
        return True, []

    def reload_if_changed(self) -> tuple[bool, list[str]]:
        """Reload only if any recipe or hook file's mtime changed."""
        snap = _directory_snapshot(self._dirs, self._config.hooks_dir)
        if snap == self._last_snapshot:
            return False, []
        self._last_snapshot = snap
        return self.reload_now()
