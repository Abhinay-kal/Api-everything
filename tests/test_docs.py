"""The documentation's examples must keep working, or the docs are lying."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from api_everything.recipe import Recipe

GUIDE = Path(__file__).parent.parent / "docs" / "RECIPES.md"


def yaml_block_after(heading: str) -> str:
    text = GUIDE.read_text()
    section = text.split(heading, 1)[1]
    match = re.search(r"```yaml\n(.*?)```", section, re.DOTALL)
    assert match, f"no yaml block after {heading!r}"
    return match.group(1)


def test_the_guides_complete_example_is_a_valid_recipe():
    recipe = Recipe.model_validate(yaml.safe_load(yaml_block_after("## A complete example")))
    assert recipe.name == "shop.search"
    assert recipe.params["q"].max_length == 100
    assert recipe.check.params == {"q": "shoes"}


def test_the_guides_check_block_example_is_valid_inside_a_recipe():
    check = yaml.safe_load(yaml_block_after("## The check block"))["check"]
    data = {
        "schema_version": 1,
        "name": "shop.search",
        "url": "https://shop.example.com/search?q={{q}}",
        "params": {"q": {"type": "string"}},
        "matcher": {"url_regex": "/api"},
        "check": check,
    }
    assert Recipe.model_validate(data).check.expect[0].non_empty is True


def test_the_guides_collect_and_extract_examples_are_valid_recipe_fragments():
    base = {
        "schema_version": 1,
        "name": "shop.search",
        "url": "https://shop.example.com/search",
        "matcher": {"url_regex": "/api"},
        "check": {"expect": [{"path": "$.x"}]},
    }
    collect = yaml.safe_load(yaml_block_after("## Collecting several responses"))
    extract = yaml.safe_load(yaml_block_after("## Reshaping the result"))
    recipe = Recipe.model_validate({**base, **collect, **extract})
    assert recipe.collect == "all" and recipe.max_count == 50
    assert set(recipe.extract) == {"titles", "first_price"}


def test_the_guide_lists_every_recipe_field():
    """If a field is added to the schema, the guide's field table must mention it."""
    text = GUIDE.read_text()
    for field in Recipe.model_fields:
        assert f"`{field}`" in text, f"docs/RECIPES.md does not mention the {field!r} field"
