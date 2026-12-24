import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable


class RateLimiter:
    """Keeps one API key under the TMS limit of 30 requests a minute.

    The TMS resets its counter on its own clock. We do not rely on matching that
    clock: at most `limit` calls in ANY 60 seconds is within the limit however the
    minutes line up. Background work may use only part of the allowance, so
    customers never wait behind polling.
    """

    def __init__(
        self,
        limit: int = 29,
        reserved: int = 9,
        window: float = 60,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._limit = limit
        self._background_limit = limit - reserved
        self._window = window
        self._clock = clock
        self._sleep = sleep
        self._calls: deque[float] = deque()
        self._paused_until = 0.0

    async def acquire(self, *, urgent: bool) -> None:
        """Wait for permission to send one request."""
        while (wait := self._wait_needed(urgent)) > 0:
            await self._sleep(wait)
        self._calls.append(self._clock())

    def pause(self, seconds: float) -> None:
        """The TMS returned 429, so something else is using this key too."""
        self._paused_until = max(self._paused_until, self._clock() + seconds)

    def _wait_needed(self, urgent: bool) -> float:
        now = self._clock()
        while self._calls and self._calls[0] <= now - self._window:
            self._calls.popleft()
        wait = self._paused_until - now
        allowed = self._limit if urgent else self._background_limit
        if len(self._calls) >= allowed:
            # The moment when enough old calls have left the window.
            wait = max(wait, self._calls[len(self._calls) - allowed] + self._window - now)
        return wait
