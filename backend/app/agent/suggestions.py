"""Reply buttons under the chat. A tap sends plain text, exactly as if the customer typed it.

Our rules understand every text here without AI; a test checks this in all four languages.
"""

from datetime import date, datetime, timedelta
from typing import Any

from app.agent import calendar
from app.agent.templates import WEEKDAY_NAMES, slot_name

TEXTS = {
    "yes": {"en": "Yes", "hi": "हाँ", "hinglish": "Haan", "ta": "ஆம்"},
    "no": {"en": "No", "hi": "नहीं", "hinglish": "Nahi", "ta": "இல்லை"},
    "again": {
        "en": "Deliver it again",
        "hi": "दोबारा भेज दें",
        "hinglish": "Dobara bhej do",
        "ta": "மீண்டும் அனுப்புங்கள்",
    },
    "return": {
        "en": "Return it",
        "hi": "वापस भेज दें",
        "hinglish": "Wapas bhej do",
        "ta": "திருப்பி அனுப்புங்கள்",
    },
    "online": {
        "en": "Pay online",
        "hi": "ऑनलाइन भुगतान",
        "hinglish": "Online pay karna hai",
        "ta": "ஆன்லைனில் செலுத்துகிறேன்",
    },
}
TOMORROW = {"en": "Tomorrow", "hi": "कल", "hinglish": "Kal", "ta": "நாளை"}
SLOTS = tuple(calendar.SLOT_STARTS)


def suggest(
    state: str, question: str, details: dict[str, Any], language: str, now: datetime
) -> list[str]:
    """Likely answers to the agent's last question. Empty when only typing makes sense."""
    if state == "confirming":
        return [TEXTS[k][language] for k in ("yes", "no")]
    if state != "collecting":
        return []
    if question == "refused":
        return [TEXTS[k][language] for k in ("again", "return")]
    if question == "payment":
        return [TEXTS["online"][language], *_times(details, language, now)]
    if question in ("slot", "change"):
        return _times(details, language, now)
    return []  # addresses must be typed


def _times(details: dict[str, Any], language: str, now: datetime) -> list[str]:
    day, slot = details.get("day"), details.get("slot")
    if day:
        chosen = date.fromisoformat(day)
        open_slots = [s for s in SLOTS if calendar.is_bookable(chosen, s, now)]
        return [slot_name(s, language).capitalize() for s in open_slots]
    today = calendar.today(now)
    days = [today + timedelta(days=n) for n in range(1, calendar.DAYS_AHEAD + 1)]
    days = [d for d in days if calendar.is_bookable(d, None, now)]
    if slot:
        return [_name(d, slot, language, today) for d in days]
    return [_name(days[0], s, language, today) for s in SLOTS]


def _name(day: date, slot: str, language: str, today: date) -> str:
    """For example "Tomorrow evening" or "Monday evening"."""
    names = WEEKDAY_NAMES["en" if language == "hinglish" else language]
    word = TOMORROW[language] if (day - today).days == 1 else names[day.weekday()]
    return f"{word} {slot_name(slot, language)}"
