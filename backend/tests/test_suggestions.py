"""Reply buttons: every text must work without AI, in every language."""

from datetime import date, datetime

import pytest

from app.agent.calendar import IST, is_bookable
from app.agent.rules import detect_language, read_message
from app.agent.suggestions import suggest
from app.agent.templates import LANGUAGES

SATURDAY = datetime(2026, 12, 26, 10, tzinfo=IST)  # tomorrow is a Sunday
MONDAY = datetime(2026, 12, 28, 10, tzinfo=IST)


def read(text, now, language):
    m = read_message(text, now.date())
    assert m.understood and not m.partial and not m.unsure, text
    assert detect_language(text) in (language, None), text  # a tap must not switch language
    return m


@pytest.mark.parametrize("language", LANGUAGES)
def test_answers_mean_what_they_say(language):
    def meanings(state, question, *names):
        texts = suggest(state, question, {}, language, MONDAY)
        found = [read(t, MONDAY, language) for t in texts[: len(names)]]
        assert all(getattr(m, n) for m, n in zip(found, names, strict=True))

    meanings("confirming", "confirm", "yes", "no")
    meanings("collecting", "refused", "wants_delivery", "wants_return")
    meanings("collecting", "payment", "pay_online")


@pytest.mark.parametrize("now", [SATURDAY, MONDAY])
@pytest.mark.parametrize("language", LANGUAGES)
def test_every_offered_time_can_be_booked(language, now):
    for details in ({}, {"slot": "evening"}):
        texts = suggest("collecting", "slot", details, language, now)
        assert len(texts) >= 2
        for text in texts:
            m = read(text, now, language)
            assert is_bookable(m.day, m.slot, now), text


@pytest.mark.parametrize("language", LANGUAGES)
def test_only_open_slots_for_a_chosen_day(language):
    today = {"day": date(2026, 12, 28).isoformat()}
    texts = suggest("collecting", "slot", today, language, MONDAY)
    assert [read(t, MONDAY, language).slot for t in texts] == ["afternoon", "evening"]


@pytest.mark.parametrize(
    ("state", "question"),
    [("collecting", "address"), ("collecting", "pincode"), ("needs_human", "slot"),
     ("human_active", "slot"), ("resolved", "confirm"), ("opted_out", "slot")],
)  # fmt: skip
def test_no_buttons_when_they_would_not_help(state, question):
    assert suggest(state, question, {}, "en", MONDAY) == []
