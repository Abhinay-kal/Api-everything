"""Tests for `api-everything codegen` (TypeScript and Python client generation)."""

from __future__ import annotations

from api_everything.codegen import generate_python, generate_typescript
from api_everything.recipe.schema import Recipe


def _sample_recipe() -> Recipe:
    return Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "hackernews.search",
            "url": "https://hn.algolia.com/?q={{q}}",
            "params": {"q": {"type": "string", "description": "Query"}},
            "matcher": {"url_regex": r"algolia\.net/1/indexes"},
            "check": {
                "params": {"q": "playwright"},
                "expect": [{"path": "$.hits", "type": "list"}],
            },
        }
    )


def test_generate_typescript_emits_interfaces_and_client():
    ts = generate_typescript([_sample_recipe()])
    assert "export interface HackernewsSearchParams" in ts
    assert "q: string;" in ts
    assert "export class ApiEverythingClient" in ts
    assert "async hackernewsSearch(params: HackernewsSearchParams)" in ts


def test_generate_python_emits_typed_client():
    py = generate_python([_sample_recipe()])
    assert "class TypedClient(Client):" in py
    assert "def hackernews_search(self, q: str)" in py
    compile(py, "generated_client.py", "exec")
