"""Two rules that hold everywhere: no false promises, and no private data in logs."""

import logging
import re
import time
from collections import deque

from app.agent.rules import DISCOUNT, Phrases, clean, words

MONEY_OFF = re.compile(
    r"(?:\d+\s*(?:%|percent|प्रतिशत|சதவீத\w*)|(?:₹|rs\.?|inr)\s*\d+)\s*(?:off|less|back|kam|कम|குறைவு)"
)
DENIAL = Phrases(
    """not|no|cannot|cant|unable|never|nahi|nahin|mat|नहीं|नही|मत|முடியாது|இல்லை|இயலாது|mudiyathu
    illai"""
)


def makes_promise(text: str) -> bool:
    """True if a sentence offers money back or off. "We cannot offer refunds" is fine."""
    for sentence in re.split(r"(?<=[^\s.])[.!?।](?=\s|$)|\n", text):
        plain = clean(sentence)
        tokens = words(plain)
        if (DISCOUNT.found(tokens) or MONEY_OFF.search(plain)) and not DENIAL.found(tokens):
            return True
    return False


_REDACTIONS = [
    (re.compile(r"(?<=://)[^\s:/@]+:[^\s@]+(?=@)"), "[LOGIN]"),
    (re.compile(r"\b(?:tms_|gsk_|AIza)[\w\-]{4,}|(?<=Bearer )\S+"), "[KEY]"),
    # Chat links and webhook addresses work like passwords. Eight characters still identify them.
    (re.compile(r"\b([0-9a-f]{8})[0-9a-f]{24,}(?:\.[0-9a-f]{16,})?\b"), r"\1…"),
    (re.compile(r"[\w.\-+]+@[\w.\-]+\w"), "[CONTACT]"),
    (re.compile(r"(?<![\w])(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}(?!\w)"), "[PHONE]"),
    (re.compile(r"(?<=/pincodes/)\d+"), "[PINCODE]"),
]


def redact(text: str) -> str:
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


class RedactingFormatter(logging.Formatter):
    """Cleans the finished line, so error traces are covered too."""

    def __init__(self, inner: logging.Formatter) -> None:
        super().__init__()
        self._inner = inner

    def format(self, record: logging.LogRecord) -> str:
        return redact(self._inner.format(record))


def protect_logs() -> None:
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            if not isinstance(handler.formatter, RedactingFormatter):
                handler.setFormatter(RedactingFormatter(handler.formatter or logging.Formatter()))


class Throttle:
    """At most `limit` uses in any `seconds`. We run one process, so memory is enough."""

    def __init__(self, limit: int, seconds: float) -> None:
        self._limit, self._seconds = limit, seconds
        self._used: deque[float] = deque()

    def allow(self) -> bool:
        now = time.monotonic()
        while self._used and self._used[0] <= now - self._seconds:
            self._used.popleft()
        if len(self._used) >= self._limit:
            return False
        self._used.append(now)
        return True
