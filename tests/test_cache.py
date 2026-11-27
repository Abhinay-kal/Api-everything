"""Tests for the bounded in-memory TTL response cache and recipe `cache_ttl` schema."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from api_everything.cache import ResponseCache, make_cache_key
from api_everything.recipe.schema import Recipe


def _recipe_dict(**overrides) -> dict:
    base = {
        "schema_version": 1,
        "name": "demo.items",
        "url": "https://example.com/?q={{q}}",
        "params": {"q": {"type": "string"}},
        "matcher": {"url_regex": r"example\.com/api"},
        "check": {"params": {"q": "test"}, "expect": [{"path": "$.ok", "type": "boolean"}]},
    }
    base.update(overrides)
    return base


def test_recipe_cache_ttl_defaults_to_zero_and_validates_bounds():
    r = Recipe.model_validate(_recipe_dict())
    assert r.cache_ttl == 0

    r_ok = Recipe.model_validate(_recipe_dict(cache_ttl=300))
    assert r_ok.cache_ttl == 300

    with pytest.raises(ValidationError):
        Recipe.model_validate(_recipe_dict(cache_ttl=-1))

    with pytest.raises(ValidationError):
        Recipe.model_validate(_recipe_dict(cache_ttl=86401))


def test_response_cache_hit_and_ttl_expiry():
    now = [100.0]
    cache = ResponseCache(max_entries=8, clock=lambda: now[0])
    key = make_cache_key("demo.items", "1", "none", {"q": "hello"})

    assert cache.get(key) is None
    cache.put(key, {"items": [1, 2]}, {"recipe": "demo.items", "status": 200}, ttl_seconds=10)

    now[0] = 104.5
    hit = cache.get(key)
    assert hit is not None
    data, meta, age = hit
    assert data == {"items": [1, 2]}
    assert meta["status"] == 200
    assert age == pytest.approx(4.5)

    # Mutating returned data/meta must not corrupt the cached copy.
    data["items"].append(3)
    meta["status"] = 500
    again = cache.get(key)
    assert again is not None
    assert again[0] == {"items": [1, 2]}
    assert again[1]["status"] == 200

    # At or past expiry, entry is evicted.
    now[0] = 110.0
    assert cache.get(key) is None
    assert len(cache) == 0


def test_response_cache_lru_eviction():
    now = [0.0]
    cache = ResponseCache(max_entries=2, clock=lambda: now[0])
    k1 = make_cache_key("a.one", "1", "none", {"q": "1"})
    k2 = make_cache_key("a.one", "1", "none", {"q": "2"})
    k3 = make_cache_key("a.one", "1", "none", {"q": "3"})

    cache.put(k1, 1, {}, ttl_seconds=60)
    cache.put(k2, 2, {}, ttl_seconds=60)
    # Touch k1 so k2 becomes least-recently-used.
    assert cache.get(k1) is not None
    cache.put(k3, 3, {}, ttl_seconds=60)

    assert cache.get(k1) is not None
    assert cache.get(k2) is None
    assert cache.get(k3) is not None


async def test_singleflight_coalesces_concurrent_calls():
    import asyncio

    from api_everything.cache import Singleflight

    sf = Singleflight()
    key = make_cache_key("demo.items", "1", "none", {"q": "x"})
    calls = 0

    async def work():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.02)
        return {"ok": True}

    results = await asyncio.gather(
        sf.run_coalesced(key, work),
        sf.run_coalesced(key, work),
        sf.run_coalesced(key, work),
    )
    assert calls == 1
    assert [r[0] for r in results] == [{"ok": True}] * 3
    assert sorted(r[1] for r in results) == [False, True, True]
