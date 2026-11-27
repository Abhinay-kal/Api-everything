"""Record mode's pure core: no browser, so every rule here is exact and fast."""

from __future__ import annotations

import pytest

from api_everything.recipe.loader import load_recipes
from api_everything.record import (
    Candidate,
    RecordError,
    build_recipe,
    dedupe,
    describe_shape,
    expectations_for,
    matcher_for,
    name_for,
    pick_by_text,
    recipe_path,
    render_yaml,
    signature,
    signatures_match,
    template_url,
)

SECRET = "hunter2-very-private-value"


def candidate(url="https://shop.example.com/api/search?q=shoes", data=None, size=100, status=200):
    data = {"products": [{"title": SECRET}], "total": 1, "query": SECRET} if data is None else data
    return Candidate(url, status, size, describe_shape(data), data)


# --- describing a response never reveals a value ------------------------------------------


def test_a_shape_shows_key_names_types_and_counts_but_never_values():
    shape = describe_shape({"products": [{"t": SECRET}], "total": 1, "query": SECRET, "x": None})
    assert shape == "{products: list(1), total: integer, query: string, x: null}"
    assert SECRET not in shape


def test_a_long_object_and_a_list_are_summarised():
    big = {f"k{i}": i for i in range(12)}
    assert describe_shape(big).endswith("+4 more}")
    assert describe_shape([1, 2, 3]) == "list(3)"
    assert describe_shape("text") == "string"


# --- the matcher ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://www.reddit.com/r/python/search.json?q=x",
            r"www\.reddit\.com/r/python/search\.json(\?|$)",
        ),
        (
            "https://api.shop.com/v2/items/12345/reviews?page=2",
            r"api\.shop\.com/v2/items/[^/]+/reviews(\?|$)",
        ),
        (
            "https://x.io/u/123e4567-e89b-12d3-a456-426614174000/feed",
            r"x\.io/u/[^/]+/feed(\?|$)",
        ),
        ("https://x.io/a/9f8a7b6c5d4e3f2a1b0c/b", r"x\.io/a/[^/]+/b(\?|$)"),
        ("https://x.io/v2/items", r"x\.io/v2/items(\?|$)"),  # "v2" is not an id
        ("http://127.0.0.1:8799/api/items?q=a", r"127\.0\.0\.1:8799/api/items(\?|$)"),  # the port
    ],
)
def test_the_matcher_is_anchored_on_host_and_path_with_ids_generalised(url, expected):
    import re

    pattern = matcher_for(url)
    assert pattern == expected
    assert re.search(pattern, url)  # it matches the very response it was made from
    assert not re.search(pattern, url.split("?")[0] + "/extra")  # anchored at the path's end


def test_the_query_string_is_not_part_of_the_matcher():
    import re

    pattern = matcher_for("https://x.io/api/items?q=a&n=1")
    assert re.search(pattern, "https://x.io/api/items?q=totally-different")
    assert "q=" not in pattern


# --- names, templating ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("page", "api", "name"),
    [
        (
            "https://www.reddit.com/r/python",
            "https://www.reddit.com/r/python/search.json?q=a",
            "reddit.search",
        ),
        (
            "https://shop.example.co.uk/s",
            "https://api.shop.example.co.uk/v1/Products/42",
            "example.products",
        ),
        ("https://www.bank.co.in/x", "https://www.bank.co.in/api/rates", "bank.rates"),
        ("https://portal.gov.in/x", "https://portal.gov.in/api/forms", "portal.forms"),
        ("https://localhost:8000/p", "https://localhost:8000/", "localhost.data"),
        ("https://x.io/", "https://x.io/api/get_items.json", "x.get_items"),
        ("http://127.0.0.1:8799/page", "http://127.0.0.1:8799/api/items", "local.items"),
    ],
)
def test_names_are_site_dot_endpoint_and_always_valid(page, api, name):
    from api_everything.recipe.schema import RECIPE_NAME

    assert name_for(page, api) == name
    assert RECIPE_NAME.match(name)


def test_chosen_query_values_become_placeholders_and_others_stay():
    page = "https://shop.com/search?q=shoes&page=2&sort=new#top"
    url, samples = template_url(page, ["q", "page"])
    assert url == "https://shop.com/search?q={{q}}&page={{page}}&sort=new#top"
    assert samples == {"q": "shoes", "page": "2"}
    assert template_url("https://shop.com/s?q=1", []) == ("https://shop.com/s?q=1", {})


@pytest.mark.parametrize(
    ("url", "keys", "message"),
    [
        ("https://shop.com/s?q=1", ["nope"], "no query value named 'nope'"),
        ("https://shop.com/s?q=1", ["Bad-Name"], "must be lowercase"),
        ("ftp://shop.com/s", [], "http:// or https://"),
        ("shop.com/s", [], "http:// or https://"),
    ],
)
def test_bad_urls_and_parameter_names_are_explained(url, keys, message):
    with pytest.raises(RecordError, match=message):
        template_url(url, keys)


# --- choosing --------------------------------------------------------------------------------


def test_one_candidate_per_call_keeps_the_largest_response():
    a = candidate("https://x.io/api/items?page=1", {"items": [1]}, size=50)
    b = candidate("https://x.io/api/items?page=2", {"items": [1, 2, 3]}, size=300)
    c = candidate("https://x.io/api/other", {"k": 1}, size=10)
    kept = dedupe([a, c, b])
    assert [k.url for k in kept] == ["https://x.io/api/items?page=2", "https://x.io/api/other"]
    assert kept[0].seen == 2 and kept[1].seen == 1


def test_a_response_is_picked_by_a_unique_piece_of_its_url():
    found = [candidate("https://x.io/api/a"), candidate("https://x.io/api/b")]
    assert pick_by_text(found, "/api/b").url.endswith("/b")
    with pytest.raises(RecordError, match="be specific"):
        pick_by_text(found, "/api/")
    with pytest.raises(RecordError, match="no recorded response"):
        pick_by_text(found, "/zzz")


# --- the check block is structure only -------------------------------------------------------


def test_expectations_describe_structure_not_values():
    data = {"products": [{"t": SECRET}], "empty": [], "total": 3, "name": SECRET, "gone": None}
    expect = expectations_for(data)
    assert expect == [
        {"path": "$.empty", "type": "list"},
        {"path": "$.gone"},
        {"path": "$.name", "type": "string"},
        {"path": "$.products", "type": "list", "non_empty": True},
        {"path": "$.total", "type": "integer"},
    ]
    assert SECRET not in repr(expect)


def test_a_top_level_list_is_checked_at_the_root_and_odd_keys_are_skipped():
    assert expectations_for([1, 2]) == [{"path": "$", "type": "list", "non_empty": True}]
    assert expectations_for([]) == [{"path": "$", "type": "list"}]
    assert expectations_for({"a-b": 1, "ok": 2}) == [{"path": "$.ok", "type": "integer"}]
    assert expectations_for("text") == [] and expectations_for({}) == []


# --- the recipe --------------------------------------------------------------------------------


def test_the_built_recipe_is_valid_and_its_text_never_contains_response_values():
    recipe, doc = build_recipe(
        "https://shop.example.com/search?q=shoes&page=2", candidate(), param_keys=["q", "page"]
    )
    text = render_yaml(doc)
    assert recipe.name == "example.search" or recipe.name.endswith(".search")
    assert recipe.session == "none" and recipe.status == "stable"
    assert recipe.url == "https://shop.example.com/search?q={{q}}&page={{page}}"
    assert recipe.params["page"].type == "integer" and recipe.params["q"].type == "string"
    assert recipe.check.params == {"q": "shoes", "page": 2}
    assert SECRET not in text  # response values never reach the file
    assert text.startswith("# Recorded with `api-everything record`")


def test_the_same_input_always_gives_byte_identical_text():
    def make() -> str:
        _, doc = build_recipe("https://s.example.com/p?q=a", candidate(), param_keys=["q"])
        return render_yaml(doc)

    assert make() == make()


def test_a_profile_recording_writes_the_profile_session_and_an_experimental_note():
    recipe, doc = build_recipe("https://s.example.com/p", candidate(), profile="acct")
    assert recipe.session == "profile:acct"
    note_recipe, note_doc = build_recipe(
        "https://s.example.com/p", candidate(), experimental_note="x"
    )
    assert note_recipe.status == "experimental"
    assert "# NOT VERIFIED: the page never made that call\n" in render_yaml(
        note_doc, note="the page\nnever   made that call"
    )


def test_a_response_with_nothing_to_assert_on_is_refused():
    with pytest.raises(RecordError, match="nothing to check|no named keys"):
        build_recipe("https://s.example.com/p", candidate(data={}))


def test_a_written_recipe_loads_with_the_real_loader_at_the_path_record_uses(tmp_path):
    recipe, doc = build_recipe("https://s.example.com/p?q=a", candidate(), param_keys=["q"])
    target = recipe_path(tmp_path, recipe.name)
    target.parent.mkdir(parents=True)
    target.write_text(render_yaml(doc))
    loaded = load_recipes(tmp_path)  # raises if the file is invalid or misnamed for its path
    assert recipe.name in loaded.recipes


# --- keys that are data, structure signatures, same-path calls ---------------------------------


def test_keys_that_look_like_ids_are_not_used_in_the_check():
    data = {"user_8841": {"x": 1}, "123456": 1, "token": "a" * 3, "items": [1]}
    paths = [e["path"] for e in expectations_for(data)]
    assert paths == ["$.items", "$.token"]  # no user_8841, no 123456


def test_a_signature_is_structure_with_no_values_and_no_list_lengths():
    a = {"data": {"items": [{"id": 1, "t": "x"}, {"id": 2, "t": "y"}], "n": 3}}
    b = {"data": {"items": [{"id": 9, "t": "z"}], "n": 7}}
    assert signature(a) == signature(b)  # same shape, different values and lengths
    assert "x" not in repr(signature(a))
    assert signature({"a": 1, "b": "s"}) == {"a": "integer", "b": "string"}
    assert signature([]) == [] and signature([{"k": 1}]) == [{"k": "integer"}]


def test_different_structures_do_not_match_but_null_matches_anything():
    assert signatures_match(signature({"a": {"x": 1}}), signature({"a": {"x": 2}}))
    assert not signatures_match(signature({"a": 1}), signature({"b": 1}))
    assert not signatures_match(signature({"a": 1}), signature({"a": "s"}))
    assert signatures_match(signature({"a": None}), signature({"a": {"x": 1}}))  # optional field
    assert signatures_match(signature({"l": []}), signature({"l": [{"x": 1}]}))  # empty vs not


def test_responses_on_one_path_with_different_structures_stay_separate_rows():
    a = candidate("https://x.io/graphql?n=1", {"data": {"first": 1}}, size=30)
    b = candidate("https://x.io/graphql?n=2", {"data": {"second": [1]}}, size=40)
    same = candidate("https://x.io/graphql?n=3", {"data": {"first": 9}}, size=90)
    kept = dedupe([a, b, same])
    assert [k.url for k in kept] == ["https://x.io/graphql?n=3", "https://x.io/graphql?n=2"]
    assert kept[0].seen == 2  # a and `same` have one structure; the larger is kept


def test_the_file_header_does_not_claim_more_than_it_can():
    _, doc = build_recipe("https://s.example.com/p", candidate())
    head = render_yaml(doc).split("schema_version")[0]
    assert "No response values, headers or cookies are stored" in head
    assert "can themselves contain data" in head and "before sharing" in head


def test_extract_graphql_operations_from_post_and_query():
    from api_everything.record import extract_graphql_operations

    assert extract_graphql_operations(
        "https://x.io/graphql", '{"operationName":"SearchItems","variables":{}}'
    ) == ["SearchItems"]
    assert extract_graphql_operations(
        "https://x.io/graphql",
        b'[{"operationName":"OpA"},{"operationName":"OpB"}]',
    ) == ["OpA", "OpB"]
    assert extract_graphql_operations(
        "https://x.io/graphql?operationName=GetUser", None
    ) == ["GetUser"]
    assert extract_graphql_operations("https://x.io/graphql", "not-json") == []


def test_coalesce_actions_and_build_recipe_with_actions_and_graphql():
    from api_everything.record import coalesce_actions

    raw = [
        {"action": "click", "selector": "#tab"},
        {"action": "click", "selector": "#tab"},
        {"action": "click", "selector": "input[name=\"q\"]"},
        {"action": "type", "selector": "input[name=\"q\"]", "text": "p"},
        {"action": "type", "selector": "input[name=\"q\"]", "text": "playwright"},
    ]
    actions = coalesce_actions(raw)
    assert actions == [
        {"action": "click", "selector": "#tab"},
        {"action": "type", "selector": "input[name=\"q\"]", "text": "playwright"},
    ]

    c = Candidate("https://x.io/graphql", 200, 50, "dict", {"data": {"items": [1]}},
                  graphql_operation="SearchItems")
    recipe, doc = build_recipe("https://x.io/", c, actions=actions)
    assert recipe.matcher.graphql_operation == "SearchItems"
    assert len(recipe.actions) == 2
    assert doc["matcher"]["graphql_operation"] == "SearchItems"
