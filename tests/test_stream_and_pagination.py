"""Tests for declarative pagination schema, deduplication, and `/v1/stream/{name}`."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from api_everything.engine import _dedupe_matches, _Match
from api_everything.recipe.schema import Recipe


def test_paginate_schema_validation_and_dedupe():
    r = Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "demo.list",
            "url": "https://example.com/?page={{page}}",
            "params": {"page": {"type": "integer", "required": False, "default": 1}},
            "collect": "all",
            "deadline_seconds": 15.0,
            "paginate": {"param": "page", "start": 1, "max_pages": 3, "dedupe_by": "$.id"},
            "matcher": {"url_regex": r"/api/list"},
            "check": {"expect": [{"path": "$.id"}]},
        }
    )
    assert r.deadline_seconds == 15.0
    assert r.paginate is not None and r.paginate.max_pages == 3

    matches = [
        _Match("https://x/1", 200, {"id": 1}),
        _Match("https://x/2", 200, {"id": 1}),
        _Match("https://x/3", 200, {"id": 2}),
    ]
    deduped = _dedupe_matches(matches, "$.id")
    assert [m.data["id"] for m in deduped] == [1, 2]

    with pytest.raises(ValidationError):
        Recipe.model_validate(
            {
                "schema_version": 1,
                "name": "demo.bad",
                "url": "https://example.com/",
                "paginate": {"next_selector": ".next", "param": "page"},
                "matcher": {"url_regex": r"/api"},
                "check": {"expect": [{"path": "$.id"}]},
            }
        )
