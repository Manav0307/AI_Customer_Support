import asyncio

import pytest

from app.tms.limiter import RateLimiter


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


def limiter(time: FakeTime) -> RateLimiter:
    return RateLimiter(clock=time.clock, sleep=time.sleep)


@pytest.mark.parametrize(("urgent", "most"), [(True, 29), (False, 20)])
async def test_never_exceeds_the_limit_in_any_minute(urgent, most):
    time, sent = FakeTime(), []
    limit = limiter(time)
    for _ in range(150):
        await limit.acquire(urgent=urgent)
        sent.append(time.now)
        time.now += 0.7
    busiest = max(sum(start <= t < start + 60 for t in sent) for start in sent)
    assert busiest == most


async def test_a_customer_does_not_wait_behind_polling():
    time = FakeTime()
    limit = limiter(time)
    for _ in range(20):
        await limit.acquire(urgent=False)
    await limit.acquire(urgent=True)
    assert time.now == 0
    await limit.acquire(urgent=False)
    assert time.now >= 60


async def test_everyone_waits_after_a_429():
    time = FakeTime()
    limit = limiter(time)
    limit.pause(25)
    await limit.acquire(urgent=True)
    assert time.now == 25


async def test_simultaneous_callers_share_the_limit():
    limit = RateLimiter(limit=3, reserved=0, window=0.2)
    start = asyncio.get_running_loop().time()
    await asyncio.gather(*(limit.acquire(urgent=True) for _ in range(7)))
    assert asyncio.get_running_loop().time() - start >= 0.38
