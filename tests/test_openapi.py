"""Tests for per-recipe typed OpenAPI schema generation."""

from __future__ import annotations

from api_everything.openapi import build_recipe_paths, infer_data_schema
from api_everything.recipe.schema import Recipe


def _make_recipe(**overrides) -> Recipe:
    base = {
        "schema_version": 1,
        "name": "hackernews.search",
        "description": "Search Hacker News stories",
        "url": "https://hn.algolia.com/?q={{q}}&limit={{limit}}",
        "params": {
            "q": {"type": "string", "description": "Search query", "max_length": 120},
            "limit": {"type": "integer", "required": False, "default": 10},
        },
        "matcher": {"url_regex": r"algolia\.net/1/indexes"},
        "check": {
            "params": {"q": "playwright"},
            "expect": [
                {"path": "$.hits", "non_empty": True, "type": "list"},
                {"path": "$.hits[*].title", "non_empty": True, "type": "string"},
                {"path": "$.hits[*].points", "type": "integer"},
            ],
        },
    }
    base.update(overrides)
    return Recipe.model_validate(base)


def test_infer_data_schema_from_nested_jsonpath_expectations():
    schema = infer_data_schema(_make_recipe())
    assert schema["type"] == "object"
    hits = schema["properties"]["hits"]
    assert hits["type"] == "array"
    assert hits["items"]["properties"]["title"] == {"type": "string"}
    assert hits["items"]["properties"]["points"] == {"type": "integer"}


def test_infer_data_schema_for_extract_and_collect_all():
    r_extract = _make_recipe(extract={"titles": "$.hits[*].title"})
    s_extract = infer_data_schema(r_extract)
    assert s_extract["required"] == ["titles"]
    assert s_extract["properties"]["titles"]["type"] == "array"

    r_all = _make_recipe(collect="all")
    s_all = infer_data_schema(r_all)
    assert s_all["type"] == "array"
    assert s_all["items"]["type"] == "object"


def test_build_recipe_paths_emits_typed_get_and_post():
    paths = build_recipe_paths([_make_recipe(cache_ttl=60, status="experimental")])
    item = paths["/v1/run/hackernews.search"]

    get_op = item["get"]
    assert get_op["operationId"] == "run_hackernews_search_get"
    assert get_op["deprecated"] is True
    assert get_op["tags"] == ["recipes:experimental"]
    assert "Cache TTL: `60s`" in get_op["description"]

    by_name = {p["name"]: p for p in get_op["parameters"]}
    assert by_name["q"]["required"] is True
    assert by_name["q"]["schema"]["maxLength"] == 120
    assert by_name["limit"]["required"] is False
    assert by_name["limit"]["schema"]["default"] == 10

    post_schema = item["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert post_schema["required"] == ["q"]
    assert post_schema["properties"]["limit"]["type"] == "integer"
