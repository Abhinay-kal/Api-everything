import asyncio

import pytest

from api_everything.config import RateLimitConfig
from api_everything.errors import RunError
from api_everything.ratelimit import RateLimiter


class FakeTime:
    """A clock that only moves when something sleeps, so tests are instant and exact."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


def limiter(rate=1.0, burst=2, max_wait=5.0, overrides=None):
    fake = FakeTime()
    default = RateLimitConfig(rate_per_second=rate, burst=burst, max_wait_seconds=max_wait)
    table = overrides or {}
    return RateLimiter(lambda d: table.get(d, default), clock=fake, sleep=fake.sleep), fake


async def test_a_burst_goes_through_then_runs_are_spaced_out():
    rl, _ = limiter(rate=1, burst=2)
    delays = [await rl.acquire("a.com") for _ in range(5)]
    assert delays == [0, 0, 1, 1, 1]


async def test_the_bucket_refills_while_idle():
    rl, fake = limiter(rate=1, burst=2)
    for _ in range(3):
        await rl.acquire("a.com")
    fake.now += 10  # a long quiet period
    assert [await rl.acquire("a.com") for _ in range(3)] == [0, 0, 1]


async def test_a_run_that_would_wait_too_long_is_rejected_with_retry_after():
    rl, fake = limiter(rate=1, burst=1, max_wait=0)
    assert await rl.acquire("a.com") == 0
    with pytest.raises(RunError) as err:
        await rl.acquire("a.com")
    assert err.value.code == "rate_limited"
    assert err.value.http_status == 429
    assert err.value.meta["retry_after"] == 1
    assert err.value.meta["domain"] == "a.com"
    fake.now += 1
    assert await rl.acquire("a.com") == 0  # and it works again once the time has passed


async def test_a_rejected_run_does_not_use_up_a_slot():
    rl, fake = limiter(rate=1, burst=1, max_wait=0)
    await rl.acquire("a.com")
    for _ in range(5):
        with pytest.raises(RunError):
            await rl.acquire("a.com")
    fake.now += 1
    assert await rl.acquire("a.com") == 0  # the five rejections did not push it further out


async def test_waiting_up_to_the_cap_is_allowed():
    rl, _ = limiter(rate=1, burst=1, max_wait=3)
    delays = [await rl.acquire("a.com") for _ in range(4)]
    assert delays == [0, 1, 1, 1]
    # next in line would wait 1s, still within the cap


async def test_retry_after_is_how_long_until_the_wait_would_fit_under_the_cap():
    rl, fake = limiter(rate=0.5, burst=1, max_wait=1)  # one slot every 2 seconds
    await rl.acquire("a.com")  # served at t=0; the next slot is due at t=2
    with pytest.raises(RunError) as err:
        await rl.acquire("a.com")  # would wait 2s, the cap is 1s
    assert err.value.meta["retry_after"] == 1
    fake.now += 1  # one second later the wait is 1s, which fits
    assert await rl.acquire("a.com") == 1


async def test_domains_are_limited_independently():
    rl, _ = limiter(rate=1, burst=1, max_wait=0)
    await rl.acquire("a.com")
    assert await rl.acquire("b.com") == 0
    with pytest.raises(RunError):
        await rl.acquire("a.com")


async def test_per_domain_overrides_apply():
    fast = RateLimitConfig(rate_per_second=1000, burst=1000, max_wait_seconds=0)
    rl, _ = limiter(rate=1, burst=1, max_wait=0, overrides={"local": fast})
    for _ in range(50):
        assert await rl.acquire("local") == 0
    await rl.acquire("other.com")
    with pytest.raises(RunError):
        await rl.acquire("other.com")


async def test_the_caller_can_lower_the_maximum_wait_but_not_raise_it():
    rl, _ = limiter(rate=1, burst=1, max_wait=5)
    await rl.acquire("a.com")  # next slot in 1s
    with pytest.raises(RunError):
        await rl.acquire("a.com", max_wait=0.5)  # the caller cannot afford 1s
    rl2, _ = limiter(rate=1, burst=1, max_wait=0)
    await rl2.acquire("a.com")
    with pytest.raises(RunError):
        await rl2.acquire("a.com", max_wait=100)  # the configured cap still wins


async def test_concurrent_runs_get_distinct_slots():
    """Real clock: five runs arriving together must be spread out, never share a slot."""
    default = RateLimitConfig(rate_per_second=50, burst=1, max_wait_seconds=5)
    rl = RateLimiter(lambda d: default)
    delays = sorted(await asyncio.gather(*(rl.acquire("a.com") for _ in range(5))))
    assert delays[0] == 0
    assert all(b > a for a, b in zip(delays, delays[1:], strict=False))
    assert delays[-1] >= 0.06  # about 4 intervals of 20ms
