"""Bounded in-memory TTL response cache for `/v1/run/{recipe}`."""

from __future__ import annotations

import asyncio
import copy
import json
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, TypeVar

T = TypeVar("T")

CacheKey = tuple[str, str, str, str]


@dataclass(slots=True)
class _CacheEntry:
    data: Any
    meta: dict[str, Any]
    stored_at: float
    expires_at: float


def make_cache_key(
    recipe_name: str,
    recipe_version: str,
    session: str,
    bound_params: Mapping[str, Any],
) -> CacheKey:
    """Build a deterministic cache key from recipe identity, session, and bound params."""
    canonical = json.dumps(dict(bound_params), sort_keys=True, separators=(",", ":"))
    return (recipe_name, recipe_version, session, canonical)


class ResponseCache:
    """Bounded LRU + TTL cache storing JSON-safe `(data, meta)` results in memory."""

    def __init__(
        self,
        *,
        max_entries: int = 512,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_entries = max(1, max_entries)
        self._clock = clock
        self._entries: OrderedDict[CacheKey, _CacheEntry] = OrderedDict()

    def get(self, key: CacheKey) -> tuple[Any, dict[str, Any], float] | None:
        """Return `(data, meta, age_seconds)` on a fresh hit, or `None` on miss/expiry."""
        entry = self._entries.get(key)
        if entry is None:
            return None
        now = self._clock()
        if now >= entry.expires_at:
            del self._entries[key]
            return None
        self._entries.move_to_end(key)
        return copy.deepcopy(entry.data), dict(entry.meta), max(0.0, now - entry.stored_at)

    def put(self, key: CacheKey, data: Any, meta: Mapping[str, Any], ttl_seconds: int) -> None:
        """Store a response for `ttl_seconds`, evicting the least-recently-used entry if full."""
        if ttl_seconds <= 0:
            return
        now = self._clock()
        self._entries[key] = _CacheEntry(
            data=copy.deepcopy(data),
            meta=dict(meta),
            stored_at=now,
            expires_at=now + ttl_seconds,
        )
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    def __len__(self) -> int:
        return len(self._entries)


class Singleflight:
    """Coalesces concurrent cold-cache runs for the same cache key into one execution."""

    def __init__(self) -> None:
        self._inflight: dict[CacheKey, asyncio.Future[Any]] = {}

    async def run_coalesced(
        self, key: CacheKey, fn: Callable[[], Awaitable[T]]
    ) -> tuple[T, bool]:
        """Run `fn` once for `key`, sharing the result with concurrent waiters.

        Returns `(value, coalesced)` where `coalesced` is `True` for follower callers.
        """
        existing = self._inflight.get(key)
        if existing is not None:
            return await asyncio.shield(existing), True

        loop = asyncio.get_running_loop()
        future: asyncio.Future[Any] = loop.create_future()
        self._inflight[key] = future
        try:
            result = await fn()
        except BaseException as exc:
            if not future.done():
                future.set_exception(exc)
            raise
        else:
            if not future.done():
                future.set_result(result)
            return result, False
        finally:
            self._inflight.pop(key, None)
