"""`on_item` hands out a `collect: all` run's items as they arrive, with the run's own rules."""

from __future__ import annotations

from api_everything.engine import _item_sender, _Match
from api_everything.recipe import Recipe


def recipe(**extra) -> Recipe:
    return Recipe.model_validate(
        {
            "schema_version": 1,
            "name": "demo.list",
            "url": "https://example.com/?page={{page}}",
            "params": {"page": {"type": "integer", "required": False, "default": 1}},
            "collect": "all",
            "matcher": {"url_regex": "/api"},
            "check": {"expect": [{"path": "$.id"}]},
            **extra,
        }
    )


def sent_by(item_recipe: Recipe, cap: int, ids: list[int]) -> list[tuple]:
    out: list[tuple] = []
    send = _item_sender(item_recipe, cap, lambda data, meta: out.append((data, meta["seq"])))
    for number in ids:
        send(_Match(f"https://example.com/api/{number}", 200, {"id": number}))
    return out


def test_items_are_numbered_and_stop_at_the_cap():
    assert sent_by(recipe(), 2, [7, 8, 9]) == [({"id": 7}, 1), ({"id": 8}, 2)]


def test_items_are_deduplicated_like_the_final_result():
    paged = recipe(paginate={"param": "page", "max_pages": 3, "dedupe_by": "$.id"})
    assert sent_by(paged, 5, [1, 1, 2]) == [({"id": 1}, 1), ({"id": 2}, 2)]


def test_nothing_is_sent_early_without_a_caller_or_for_collect_first():
    assert _item_sender(recipe(), 5, None) is None
    assert _item_sender(recipe(collect="first"), 1, lambda data, meta: None) is None


def test_items_are_shaped_by_extract():
    shaped = recipe(extract={"ids": "$.id"})
    assert sent_by(shaped, 5, [3]) == [({"ids": [3]}, 1)]
