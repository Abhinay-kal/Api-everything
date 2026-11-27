"""Tests for mtime-based recipe hot-reloading (`RecipeReloader`)."""

from __future__ import annotations

from api_everything.config import Config
from api_everything.recipe.loader import LoadedRecipes, load_recipes
from api_everything.reloader import RecipeReloader

_RECIPE_YAML = """\
schema_version: 1
name: demo.live
url: "https://example.com/?q={{q}}"
params:
  q:
    type: string
matcher:
  url_regex: "example\\\\.com/api"
check:
  params:
    q: test
  expect:
    - path: "$.ok"
      type: boolean
"""


def test_reloader_detects_new_and_invalid_recipes_safely(tmp_path):
    recipes_dir = tmp_path / "recipes"
    (recipes_dir / "demo").mkdir(parents=True)
    config = Config(recipes_dir=recipes_dir)
    loaded = load_recipes(recipes_dir)
    reloader = RecipeReloader(config, loaded, {})

    assert reloader.reload_if_changed() == (False, [])

    # Add a valid recipe: reloader picks it up.
    live_path = recipes_dir / "demo" / "live.yaml"
    live_path.write_text(_RECIPE_YAML)
    changed, problems = reloader.reload_if_changed()
    assert changed is True
    assert problems == []
    assert "demo.live" in loaded.recipes

    # Corrupt the file: reloader refuses the broken edit and preserves prior valid recipes.
    live_path.write_text("schema_version: 1\nname: [broken\n")
    changed, problems = reloader.reload_now()
    assert changed is False
    assert problems
    assert "demo.live" in loaded.recipes

    # Remove the broken file and reload: cleanly disappears.
    live_path.unlink()
    changed, problems = reloader.reload_if_changed()
    assert changed is True
    assert problems == []
    assert "demo.live" not in loaded.recipes
    assert isinstance(LoadedRecipes(), LoadedRecipes)
