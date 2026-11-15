"""A per-domain token bucket that makes runs wait politely, or turns them away.

Every run touches one site, and hammering a site is the quickest way to get blocked. The
limiter allows a short burst, then spaces runs out at a steady rate. A run that would have to
wait longer than `max_wait_seconds` is rejected with 429 and a `Retry-After` instead of
sitting in a queue, so callers always get a prompt answer.

It uses the "virtual scheduling" form of a token bucket (GCRA): per domain it keeps only one
number, the earliest time the next token is due, which makes reservation exact and cheap
even with many runs arriving at once.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Awaitable, Callable

from api_everything.config import RateLimitConfig
from api_everything.errors import RunError


class RateLimiter:
    def __init__(
        self,
        limit_for: Callable[[str], RateLimitConfig],
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._limit_for = limit_for
        self._clock = clock
        self._sleep = sleep
        # Per domain: the theoretical arrival time of the next token (see module docstring).
        self._due: dict[str, float] = {}

    async def acquire(self, domain: str, *, max_wait: float | None = None) -> float:
        """Wait for this domain's next slot and return how long we waited.

        Raises RunError("rate_limited", 429) if the wait would exceed the configured maximum
        (or the smaller `max_wait` the caller can still afford). A rejected run consumes
        nothing, so it does not make later runs wait longer.
        """
        limit = self._limit_for(domain)
        interval = 1.0 / limit.rate_per_second
        burst_allowance = (limit.burst - 1) * interval
        cap = limit.max_wait_seconds if max_wait is None else min(limit.max_wait_seconds, max_wait)

        now = self._clock()
        due = self._due.get(domain, now)
        start_at = max(now, due - burst_allowance)
        delay = start_at - now
        if delay > cap:
            retry_after = max(1, math.ceil(delay - cap))
            raise RunError(
                "rate_limited",
                f"{domain} is being rate limited; retry in about {retry_after}s",
                http_status=429,
                meta={"domain": domain, "retry_after": retry_after},
            )
        # Nothing awaits between reading and writing `_due`, so concurrent runs cannot both
        # claim the same slot.
        self._due[domain] = max(now, due) + interval
        if delay > 0:
            await self._sleep(delay)
        return delay
