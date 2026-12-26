"""What each brand lets the agent do.

A brand can narrow the agent, never widen it. STOP, privacy, the check for promises and
the customer's clear yes are not settings. The team's own actions are not limited either.
"""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BrandSettings

Tone = Literal["neutral", "friendly", "formal"]
Language = Literal["en", "hi", "hinglish", "ta"]
Action = Literal["reattempt", "address", "payment-mode", "rto"]

# What a customer can still read when their own language is switched off
CLOSEST = {"hinglish": ("hi", "en"), "hi": ("hinglish", "en"), "ta": ("en",), "en": ("hinglish",)}


@dataclass(frozen=True)
class BrandRules:
    tone: Tone = "neutral"
    languages: tuple[Language, ...] = ("en", "hi", "hinglish", "ta")
    actions: tuple[Action, ...] = ("reattempt", "address", "payment-mode", "rto")

    def speak(self, language: str) -> str:
        """The customer's language, or the closest one this brand allows."""
        choices = (language, *CLOSEST[language], *self.languages)
        return next(c for c in choices if c in self.languages)


async def read_rules(session: AsyncSession, tenant_id: int, brand: str) -> BrandRules:
    saved = await session.get(BrandSettings, (tenant_id, brand))
    if saved is None:
        return BrandRules()
    return BrandRules(saved.tone, tuple(saved.languages), tuple(saved.actions))
