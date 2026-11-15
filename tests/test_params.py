import pytest

from api_everything.errors import RunError
from api_everything.recipe import Param, bind_params, render
from api_everything.recipe.params import placeholders


def bind(declared, given):
    return bind_params({name: Param(**spec) for name, spec in declared.items()}, given)


def test_values_are_bound_as_text_with_defaults_filled_in():
    declared = {"q": {}, "n": {"type": "integer", "required": False, "default": 10}}
    assert bind(declared, {"q": "hello"}) == {"q": "hello", "n": "10"}
    assert bind(declared, {"q": "hi", "n": "3"}) == {"q": "hi", "n": "3"}


def test_an_optional_parameter_without_a_default_is_simply_absent():
    assert bind({"q": {"required": False}}, {}) == {}


@pytest.mark.parametrize(
    ("declared", "given", "fragment"),
    [
        ({"q": {}}, {}, "missing required parameter 'q'"),
        ({"q": {}}, {"q": "x", "zzz": "y"}, "unknown parameter(s): zzz"),
        ({"n": {"type": "integer"}}, {"n": "abc"}, "must be an integer"),
        ({"n": {"type": "integer"}}, {"n": True}, "must be an integer"),
        ({"n": {"type": "integer"}}, {"n": "1.5"}, "must be an integer"),
        ({"x": {"type": "number"}}, {"x": "nan"}, "finite number"),
        ({"x": {"type": "number"}}, {"x": "abc"}, "must be a number"),
        ({"b": {"type": "boolean"}}, {"b": "maybe"}, "must be a boolean"),
        ({"q": {"max_length": 3}}, {"q": "abcd"}, "longer than 3"),
        ({"q": {"pattern": "[a-z]+"}}, {"q": "ABC"}, "allowed pattern"),
    ],
)
def test_bad_input_is_a_400_that_names_the_parameter(declared, given, fragment):
    with pytest.raises(RunError) as err:
        bind(declared, given)
    assert err.value.code == "invalid_params"
    assert err.value.http_status == 400
    assert fragment in err.value.message
    assert err.value.meta["param"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("true", "true"), ("1", "true"), ("YES", "true"), (True, "true"),
     ("false", "false"), ("0", "false"), ("off", "false"), (False, "false")],
)
def test_booleans_accept_common_spellings(raw, expected):
    assert bind({"b": {"type": "boolean"}}, {"b": raw}) == {"b": expected}


def test_pattern_must_match_the_whole_value():
    declared = {"q": {"pattern": "[a-z]+"}}
    assert bind(declared, {"q": "abc"}) == {"q": "abc"}
    with pytest.raises(RunError):
        bind(declared, {"q": "abc1"})


def test_rendering_url_encodes_values_so_they_cannot_add_url_parts():
    out = render("https://e.com/s?q={{q}}", {"q": "a b&c=d/e#f"}, url_encode=True)
    assert out == "https://e.com/s?q=a%20b%26c%3Dd%2Fe%23f"


def test_rendering_a_plain_field_leaves_the_value_alone():
    assert render("find {{q}}!", {"q": "a b"}) == "find a b!"


def test_placeholders_tolerate_spaces_and_find_every_name():
    assert placeholders("{{ a }} and {{b}} and {{a}}") == {"a", "b"}
    assert placeholders("no names {here}") == set()
