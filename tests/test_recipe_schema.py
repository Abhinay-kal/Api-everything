import pytest
from pydantic import ValidationError

from api_everything.recipe import Expectation, Matcher, Recipe
from api_everything.recipe.schema import plain_origin


def make(**overrides):
    data = {
        "schema_version": 1,
        "name": "reddit.search",
        "url": "https://example.com/",
        "matcher": {"url_regex": r"/api/items"},
        "check": {"expect": [{"path": "$.items"}]},
    }
    data.update(overrides)
    return Recipe.model_validate(data)


def test_a_minimal_recipe_gets_sensible_defaults():
    recipe = make()
    assert recipe.session == "none"
    assert recipe.collect == "first"
    assert recipe.max_count == 20
    assert recipe.settle_ms == 500
    assert recipe.recipe_version == "1"
    assert recipe.actions == [] and recipe.params == {} and recipe.extract == {}
    assert recipe.hook is None
    assert recipe.matcher.accept_status is None
    assert recipe.uses_eval is False


@pytest.mark.parametrize(
    "name", ["search", "Reddit.search", "reddit.", ".search", "a.b.c", "x y.z"]
)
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


# --- session ----------------------------------------------------------------------------


def test_status_is_stable_by_default_and_may_be_experimental():
    assert make().status == "stable"
    assert make(status="experimental").status == "experimental"
    with pytest.raises(ValidationError, match="status"):
        make(status="beta")


def test_session_none_has_no_profile_and_profile_sessions_name_one():
    assert make().profile_name is None
    recipe = make(session="profile:quora")
    assert recipe.session == "profile:quora"
    assert recipe.profile_name == "quora"


@pytest.mark.parametrize(
    "session",
    ["anonymous", "profile:", "profile:UPPER", "profile:../etc", "profile:a/b", "profile", "",
     "profile:" + "x" * 65, "Profile:quora"],
)
def test_bad_sessions_are_rejected(session):
    with pytest.raises(ValidationError, match="profile:<name>"):
        make(session=session)


# --- parameters -------------------------------------------------------------------------


def test_parameters_fill_the_path_query_and_fragment():
    recipe = make(
        url="https://example.com/r/{{sub}}/search?q={{q}}#{{frag}}",
        params={"sub": {}, "q": {}, "frag": {}},
        check={"params": {"sub": "a", "q": "b", "frag": "c"}, "expect": [{"path": "$.x"}]},
    )
    assert set(recipe.params) == {"sub", "q", "frag"}


@pytest.mark.parametrize(
    "url",
    [
        "https://{{host}}/x",
        "https://example.com{{host}}/x",
        "{{scheme}}://example.com/x",
        "{{host}}",
        "ftp://example.com/",
        "example.com/x",
        "https:///x",
    ],
)
def test_a_parameter_can_never_fill_the_scheme_or_host(url):
    with pytest.raises(ValidationError, match="literal http"):
        make(url=url, params={"host": {}, "scheme": {}}, check={
            "params": {"host": "h", "scheme": "s"}, "expect": [{"path": "$.x"}]})


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example\\@shop.example.com/x",
        "https://shop.example.com\\x/y",
        "https://shop.example.com:443\\@evil.example/x",
        "https://shop.example.com@evil.example/x",
        "https://user:pass@shop.example.com/x",
        "https://user:123@shop.example.com/x",
        "https://user@shop.example.com/x",
        "https://user@[::1]/x",
        "https://[::1]\\@evil.example/x",
        "https://evil.example%2f@shop.example.com/x",
        "https://example.com\n",
        "https://example.com\r",
        "https://example.com\t",
        "https://evil.example\n@shop.example.com/x",
        "https://shöp.example.com/x",
        "https://shop.example.com:0/x",
        "https://shop.example.com:00443/x",
        "https://shop.example.com:65536/x",
        "https://shop.example.com:99999/x",
        "https://shop.example.com:99999999/x",
        "https://example.com:8\u0660/x",
        "https://example.com:8\uff10/x",
        "https://shop.example.com:abc/x",
        "https://shop.example.com:/x",
        "https://shop example.com/x",
        "http:/shop.example.com/x",
        "HTTP://example.com/x",
        "https://",
        "https://./x",
        "https://../x",
        "https://.example.com/x",
        "https://example..com/x",
        "https://example.com./x",
        "https://-bad.example/x",
        "https://bad-.example/x",
        "https://" + "a" * 64 + ".example.com/x",
        "https://" + ".".join(["a" * 50] * 6) + "/x",
        "https://0177.0.0.1/x",
        "https://127.1/x",
        "https://2130706433/x",
        "https://0x7f000001/x",
        "https://0x/x",
        "https://0x7f.0.0.1/x",
        "https://999.999.999.999/x",
        "https://[not-ipv6]/x",
        "https://[:::]/x",
        "https://[...]/x",
        "https://[1:2:3:4:5:6:7:8:9]/x",
        "https://[dead::beef::1]/x",
        "https://[::1.2.3.999]/x",
        "https://[fe80::1%25eth0]/x",
    ],
)
def test_confusing_and_non_plain_authorities_are_rejected(url):
    assert plain_origin(url) is None
    pattern = (
        r"literal http\(s\) scheme and plain host\[:port\] "
        r"\(no credentials, backslashes or parameters in the host\)"
    )
    with pytest.raises(ValidationError, match=pattern):
        make(url=url)
    with pytest.raises(ValidationError, match=pattern):
        make(actions=[{"action": "goto", "url": url}])


@pytest.mark.parametrize(
    ("url", "expected_origin"),
    [
        ("https://example.com", "https://example.com"),
        ("https://example.com/", "https://example.com"),
        ("http://localhost:8750/v1", "http://localhost:8750"),
        ("http://127.0.0.1:8799/page?x=1", "http://127.0.0.1:8799"),
        ("https://example.com:1/min-port", "https://example.com:1"),
        ("https://example.com:65535/max-port", "https://example.com:65535"),
        ("https://[::1]:8443/api", "https://[::1]:8443"),
        ("https://[0:0:0:0:0:0:0:1]/x", "https://[::1]"),
        ("https://[2001:db8::1]/items#top", "https://[2001:db8::1]"),
        ("https://Shop.Example.com/search?q=a", "https://shop.example.com"),
        ("https://a-1.b2.example.com?q=1", "https://a-1.b2.example.com"),
        ("https://example.com#section", "https://example.com"),
    ],
)
def test_plain_origins_including_ports_and_ipv6_are_accepted(url, expected_origin):
    assert plain_origin(url) == expected_origin
    assert make(url=url).url == url
    assert make(actions=[{"action": "goto", "url": url}]).actions[0].url == url


def test_an_undeclared_parameter_is_rejected():
    with pytest.raises(ValidationError, match="undeclared parameter.*q"):
        make(url="https://example.com/?q={{q}}")


def test_a_declared_but_unused_parameter_is_rejected():
    with pytest.raises(ValidationError, match="never used.*q"):
        make(params={"q": {}}, check={"params": {"q": "x"}, "expect": [{"path": "$.x"}]})


def test_parameter_names_must_be_simple():
    with pytest.raises(ValidationError, match="parameter name"):
        make(params={"Bad-Name": {}})


def test_check_params_must_satisfy_the_declaration():
    with pytest.raises(ValidationError, match="check.params.*missing required"):
        make(url="https://example.com/?q={{q}}", params={"q": {}})
    with pytest.raises(ValidationError, match="check.params.*integer"):
        make(
            url="https://example.com/?n={{n}}",
            params={"n": {"type": "integer"}},
            check={"params": {"n": "abc"}, "expect": [{"path": "$.x"}]},
        )


# --- actions ----------------------------------------------------------------------------


def test_actions_parse_by_their_action_name():
    recipe = make(
        actions=[
            {"action": "scroll", "times": 3, "until_end": True},
            {"action": "click", "selector": "#more"},
            {"action": "type", "selector": "#q", "text": "hello"},
            {"action": "wait", "ms": 100},
            {"action": "goto", "url": "https://example.com/next"},
        ]
    )
    assert [a.action for a in recipe.actions] == ["scroll", "click", "type", "wait", "goto"]


@pytest.mark.parametrize(
    "action",
    [
        {"action": "hover", "selector": "#x"},
        {"action": "scroll", "times": 0},
        {"action": "scroll", "times": 51},
        {"action": "wait", "ms": 10_001},
        {"action": "wait", "ms": -1},
        {"action": "click"},
        {"action": "click", "selector": "#x", "extra": 1},
    ],
)
def test_bad_actions_are_rejected(action):
    with pytest.raises(ValidationError):
        make(actions=[action])


def test_a_goto_action_obeys_the_same_literal_host_rule():
    with pytest.raises(ValidationError, match="literal http"):
        make(actions=[{"action": "goto", "url": "https://{{h}}/x"}], params={"h": {}},
             check={"params": {"h": "x"}, "expect": [{"path": "$.x"}]})


def test_parameters_may_appear_in_action_fields():
    recipe = make(
        params={"q": {}},
        actions=[{"action": "type", "selector": "#q", "text": "{{q}}"}],
        check={"params": {"q": "x"}, "expect": [{"path": "$.x"}]},
    )
    assert recipe.params["q"].required


def test_eval_is_detected_and_may_not_contain_parameters():
    assert make(actions=[{"action": "eval", "script": "1+1"}]).uses_eval is True
    with pytest.raises(ValidationError, match="eval script must not contain"):
        make(
            params={"q": {}},
            actions=[{"action": "eval", "script": "alert('{{q}}')"}],
            check={"params": {"q": "x"}, "expect": [{"path": "$.x"}]},
        )


# --- extract, hook, check ---------------------------------------------------------------


def test_extract_paths_are_validated_at_load():
    assert make(extract={"titles": "$.items[*].title"}).extract == {"titles": "$.items[*].title"}
    with pytest.raises(ValidationError, match="not a valid JSONPath"):
        make(extract={"bad": "$.[[nope"})


def test_logged_out_regex_is_optional_and_must_compile():
    assert make().logged_out_url_regex is None
    assert make(logged_out_url_regex=r"/login$").logged_out_url_regex == r"/login$"
    with pytest.raises(ValidationError, match="regular expression"):
        make(logged_out_url_regex="(unclosed")


@pytest.mark.parametrize("hook", ["../evil", "a/b", "Upper", "1abc", "x.y", ""])
def test_hook_must_be_a_plain_name(hook):
    with pytest.raises(ValidationError, match="plain name"):
        make(hook=hook)


def test_a_recipe_without_a_check_block_is_rejected():
    with pytest.raises(ValidationError, match="check"):
        Recipe.model_validate(
            {
                "schema_version": 1,
                "name": "a.b",
                "url": "https://example.com/",
                "matcher": {"url_regex": "x"},
            }
        )


def test_a_check_needs_at_least_one_expectation_with_a_valid_path():
    with pytest.raises(ValidationError):
        make(check={"expect": []})
    with pytest.raises(ValidationError, match="not a valid JSONPath"):
        make(check={"expect": [{"path": "$.[[nope"}]})


def test_expectations_pass_and_fail_with_reasons():
    data = {"items": [{"id": 1, "title": "a"}, {"id": 2, "title": ""}], "n": 3}
    assert Expectation(path="$.items").failures(data) == []
    assert Expectation(path="$.items", non_empty=True, type="list").failures(data) == []
    assert Expectation(path="$.items[*].id", type="integer").failures(data) == []
    assert "nothing found" in Expectation(path="$.missing").failures(data)[0]
    assert "empty value" in Expectation(path="$.items[*].title", non_empty=True).failures(data)[0]
    assert "type string" in Expectation(path="$.n", type="string").failures(data)[0]
    assert Expectation(path="$.items", non_empty=True).failures({"items": []})
    # bool is not an integer or a number for our purposes
    assert Expectation(path="$.flag", type="integer").failures({"flag": True})
