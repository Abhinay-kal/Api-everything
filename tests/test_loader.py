from pathlib import Path

import pytest

from api_everything.hooks import HookError, load_hook
from api_everything.recipe.loader import RecipeLoadError, bundled_recipes_dir, load_recipes

GOOD = """\
schema_version: 1
name: {name}
url: "https://example.com/x"
matcher:
  url_regex: '/api'
check:
  expect:
    - path: "$.x"
"""

WITH_EVAL = GOOD + """\
actions:
  - action: eval
    script: "1 + 1"
"""

WITH_HOOK = GOOD + "hook: shout\n"


def write(root: Path, site: str, endpoint: str, text: str, *, name: str | None = None) -> Path:
    path = root / site / f"{endpoint}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.format(name=name or f"{site}.{endpoint}") if "{name}" in text else text)
    return path


def test_a_valid_recipe_loads_and_remembers_its_file(tmp_path):
    path = write(tmp_path, "shop", "search", GOOD)
    loaded = load_recipes(tmp_path)
    assert list(loaded.recipes) == ["shop.search"]
    assert loaded.sources["shop.search"] == path


def test_the_bundled_recipes_are_valid_and_the_blocked_ones_are_labelled_experimental():
    loaded = load_recipes(bundled_recipes_dir())
    stable = {
        "mock.items",
        "hackernews.search",
        "github.explore",
        "wikipedia.summary",
        "mastodon.explore",
        "substack.search",
    }
    assert stable <= set(loaded.recipes)
    for name in stable:
        assert loaded.recipes[name].status == "stable"
    # Both blocked sites must stay labelled experimental.
    for name in ("reddit.search", "quora.answers"):
        assert loaded.recipes[name].status == "experimental"
    assert loaded.recipes["quora.answers"].profile_name == "quora"


def test_a_user_recipe_overrides_a_bundled_one_by_name(tmp_path):
    write(tmp_path, "mock", "items", GOOD)
    loaded = load_recipes(bundled_recipes_dir(), tmp_path)
    assert loaded.recipes["mock.items"].url == "https://example.com/x"
    assert loaded.sources["mock.items"].is_relative_to(tmp_path)


def test_the_name_must_match_the_file_path(tmp_path):
    write(tmp_path, "shop", "search", GOOD, name="shop.other")
    with pytest.raises(RecipeLoadError) as err:
        load_recipes(tmp_path)
    assert "name:" in err.value.problems[0]
    assert "'shop.search'" in err.value.problems[0]


def test_every_problem_in_every_file_is_reported_together(tmp_path):
    write(tmp_path, "a", "one", GOOD, name="a.wrong")
    write(tmp_path, "b", "two", "schema_version: 1\nname: b.two\n")  # missing fields
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "three.yaml").write_text("not: [valid")
    with pytest.raises(RecipeLoadError) as err:
        load_recipes(tmp_path)
    joined = "\n".join(err.value.problems)
    assert "a/one.yaml" in joined and "b/two.yaml" in joined and "c/three.yaml" in joined
    assert "url: Field required" in joined
    assert len(err.value.problems) >= 4


def test_validation_problems_name_the_file_and_the_field(tmp_path):
    write(tmp_path, "shop", "search", GOOD.replace("'/api'", "'(bad'"))
    with pytest.raises(RecipeLoadError) as err:
        load_recipes(tmp_path)
    assert "shop/search.yaml: matcher.url_regex: " in err.value.problems[0]


def test_a_missing_directory_is_a_problem_not_a_silent_skip(tmp_path):
    with pytest.raises(RecipeLoadError, match="does not exist"):
        load_recipes(tmp_path / "nope")


def test_none_directories_are_ignored(tmp_path):
    write(tmp_path, "shop", "search", GOOD)
    assert list(load_recipes(None, tmp_path).recipes) == ["shop.search"]


def test_stray_files_and_non_yaml_are_ignored(tmp_path):
    write(tmp_path, "shop", "search", GOOD)
    (tmp_path / "README.md").write_text("hi")
    (tmp_path / "shop" / "notes.txt").write_text("hi")
    assert list(load_recipes(tmp_path).recipes) == ["shop.search"]


def test_eval_recipes_are_refused_unless_allowed(tmp_path):
    write(tmp_path, "shop", "risky", WITH_EVAL)
    with pytest.raises(RecipeLoadError, match="allow_eval"):
        load_recipes(tmp_path)
    assert load_recipes(tmp_path, allow_eval=True).recipes["shop.risky"].uses_eval


def test_eval_in_a_logged_in_profile_needs_its_own_allow(tmp_path):
    risky = WITH_EVAL.replace("name: {name}\n", "name: {name}\nsession: profile:quora\n")
    write(tmp_path, "shop", "risky", risky)
    # allow_eval alone is not enough for a profile recipe
    with pytest.raises(RecipeLoadError, match="allow_eval_in_profiles"):
        load_recipes(tmp_path, allow_eval=True)
    # naming the recipe makes it pass
    loaded = load_recipes(tmp_path, allow_eval=True, eval_in_profiles=["shop.risky"])
    assert loaded.recipes["shop.risky"].profile_name == "quora"
    # and without allow_eval at all the first rule still applies
    with pytest.raises(RecipeLoadError, match="needs allow_eval: true"):
        load_recipes(tmp_path, eval_in_profiles=["shop.risky"])


def test_a_profile_recipe_without_eval_needs_no_extra_allow(tmp_path):
    plain = GOOD.replace("name: {name}\n", "name: {name}\nsession: profile:quora\n")
    write(tmp_path, "shop", "plain", plain)
    assert "shop.plain" in load_recipes(tmp_path).recipes


def test_a_recipe_naming_a_missing_hook_is_rejected(tmp_path):
    write(tmp_path, "shop", "hooked", WITH_HOOK)
    with pytest.raises(RecipeLoadError, match="no hooks_dir is configured"):
        load_recipes(tmp_path)
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    with pytest.raises(RecipeLoadError, match="not found"):
        load_recipes(tmp_path, hooks_dir=hooks)


def test_a_recipe_with_a_present_hook_loads(tmp_path):
    write(tmp_path, "shop", "hooked", WITH_HOOK)
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "shout.py").write_text("def transform(data, params):\n    return data\n")
    assert "shop.hooked" in load_recipes(tmp_path, hooks_dir=hooks).recipes


# --- hooks ------------------------------------------------------------------------------


def test_a_hook_is_loaded_and_called(tmp_path):
    (tmp_path / "shout.py").write_text(
        "def transform(data, params):\n    return {'loud': data['x'].upper(), 'p': dict(params)}\n"
    )
    hook = load_hook(tmp_path, "shout")
    assert hook({"x": "hi"}, {"q": "1"}) == {"loud": "HI", "p": {"q": "1"}}


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("x = 1\n", "must define a function transform"),
        ("transform = 5\n", "must define a function transform"),
        ("raise RuntimeError('nope')\n", "failed to import: RuntimeError"),
        ("def transform(:\n", "failed to import: SyntaxError"),
    ],
)
def test_broken_hooks_are_reported_clearly(tmp_path, source, message):
    (tmp_path / "bad.py").write_text(source)
    with pytest.raises(HookError, match=message):
        load_hook(tmp_path, "bad")


def test_hooks_need_a_configured_directory():
    with pytest.raises(HookError, match="no hooks_dir"):
        load_hook(None, "anything")
