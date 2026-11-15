import pytest
from pydantic import ValidationError

from api_everything.recipe import Matcher, Recipe


def make(**overrides):
    data = {
        "schema_version": 1,
        "name": "reddit.search",
        "url": "https://example.com/",
        "matcher": {"url_regex": r"/api/items"},
    }
    data.update(overrides)
    return Recipe.model_validate(data)


def test_a_minimal_recipe_gets_sensible_defaults():
    recipe = make()
    assert recipe.session == "none"
    assert recipe.collect == "first"
    assert recipe.recipe_version == "1"
    assert recipe.matcher.accept_status is None


@pytest.mark.parametrize("name", ["search", "Reddit.search", "reddit.", ".search", "a.b.c", "x y.z"])
def test_names_must_be_site_dot_endpoint(name):
    with pytest.raises(ValidationError, match="site>.<endpoint"):
        make(name=name)


def test_a_newer_schema_version_than_we_know_is_rejected():
    with pytest.raises(ValidationError, match="schema_version"):
        make(schema_version=2)


def test_unknown_keys_are_rejected_so_typos_fail_loudly():
    with pytest.raises(ValidationError, match="colect"):
        make(colect="all")
    with pytest.raises(ValidationError, match="url_regx"):
        make(matcher={"url_regx": "x"})


def test_an_invalid_regular_expression_is_rejected():
    with pytest.raises(ValidationError, match="regular expression"):
        make(matcher={"url_regex": "(unclosed"})


def test_default_matcher_accepts_only_2xx():
    matcher = Matcher(url_regex="x")
    assert matcher.accepts_status(200) and matcher.accepts_status(204)
    assert not matcher.accepts_status(199)
    assert not matcher.accepts_status(301)
    assert not matcher.accepts_status(429)
    assert not matcher.accepts_status(500)


def test_accept_status_replaces_the_default():
    matcher = Matcher(url_regex="x", accept_status=[404])
    assert matcher.accepts_status(404)
    assert not matcher.accepts_status(200)
