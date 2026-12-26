"""Phase 7: each brand sets tone, languages and allowed actions, but never weakens safety."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from test_console import Desk, fatima  # noqa: F401
from test_conversations import SCRIPT, customer  # noqa: F401

from app import costs
from app.agent.templates import LANGUAGES, TEXT, TONES
from app.brands import BrandRules
from app.metrics import Scope, read_metrics
from app.models import AiCall, Ndr
from app.safety import makes_promise

EVERYTHING = {
    "brand": "Wakefit",
    "tone": "neutral",
    "languages": ["en", "hi", "hinglish", "ta"],
    "actions": ["reattempt", "address", "payment-mode", "rto"],
}


@pytest.fixture
async def configure(customer, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")  # now the console knows the brand

    async def change(**settings) -> None:
        r = await fatima.post("/brands", **{**EVERYTHING, **settings})
        assert r.status_code == 200, r.text

    return change


def without(action: str) -> list[str]:
    return [a for a in EVERYTHING["actions"] if a != action]


async def test_the_tone_changes_the_wording_and_not_the_result(customer, configure):  # noqa: F811
    for tone, hello in (("neutral", "Hi Asha,"), ("friendly", "Hey Asha"), ("formal", "Dear Asha")):
        await configure(tone=tone)
        assert (await customer.open("CUSTOMER_NOT_REACHABLE"))[0].startswith(hello)
        asked = await customer.say("tomorrow evening")
        assert "22 December, evening" in asked and "YES" in asked
        await customer.say("yes")
        assert customer.events == ["REATTEMPT_SCHEDULED"]


def test_every_tone_keeps_the_facts_and_promises_nothing():
    import string

    def fields(text: str) -> set[str]:
        return {f for _, f, _, _ in string.Formatter().parse(text) if f}

    for tone in TONES.values():
        for key, versions in tone.items():
            assert set(versions) == set(LANGUAGES)
            for language, text in versions.items():
                assert fields(text) == fields(TEXT[key][language])
                assert not makes_promise(text)


async def test_a_language_the_brand_switched_off(customer, configure):  # noqa: F811
    import re

    await configure(languages=["en"])
    assert len(await customer.open("CUSTOMER_NOT_REACHABLE", None)) == 1  # not two languages
    asked = await customer.say("நாளை மாலை வாருங்கள்")  # still understood
    assert "22 December, evening" in asked and not re.search(SCRIPT["ta"], asked)
    assert await customer.say("செய்தி அனுப்ப வேண்டாம்")  # and STOP always works
    assert customer.events == ["CUSTOMER_OPTED_OUT"]
    assert BrandRules(languages=("hi", "ta")).speak("hinglish") == "hi"
    assert BrandRules(languages=("ta",)).speak("en") == "ta"


async def test_no_returns_without_a_person(customer, configure):  # noqa: F811
    await configure(actions=without("rto"))
    opening = await customer.open("CUSTOMER_REFUSED")
    assert "return" not in opening[0]
    assert "our team" in await customer.say("I never ordered this. Cancel it.")
    assert (await customer.chat()).handoff_reason == "not_allowed_rto"
    assert await customer.say("yes") == "" and customer.events == []


async def test_no_online_payment(customer, configure):  # noqa: F811
    await configure(actions=without("payment-mode"))
    assert "online" not in (await customer.open("COD_NOT_READY"))[0]
    reply = await customer.say("Can I pay online?")
    assert "not available" in reply and "Which day" in reply
    await customer.say("tomorrow evening")
    await customer.say("yes")
    assert customer.events == ["REATTEMPT_SCHEDULED"]


async def test_a_limit_added_after_we_asked_still_counts(customer, configure):  # noqa: F811
    await customer.open("COD_NOT_READY")
    await customer.say("Can I pay online?")
    await configure(actions=without("payment-mode"))
    assert "our team" in await customer.say("yes")
    assert customer.events == []


async def test_settings_are_checked_and_shown(customer, fatima, configure):  # noqa: F811
    for wrong in ({"languages": []}, {"tone": "rude"}, {"actions": ["refund"]}):
        assert (await fatima.post("/brands", **{**EVERYTHING, **wrong})).status_code == 422
    assert (await fatima.post("/brands", **{**EVERYTHING, "brand": "Nope"})).status_code == 404
    await configure(tone="formal")
    got = (await fatima.get("/brands")).json()
    wakefit = next(b for b in got["brands"] if b["brand"] == "Wakefit")
    assert (wakefit["tone"], wakefit["updated_by"]) == ("formal", "Fatima")
    assert set(got["examples"]) == {"neutral", "friendly", "formal"}


async def test_cost_counts_every_chat_not_only_the_rescued(customer, fatima, sessions):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")  # 1 message, then a rescue with 2 more
    await customer.say("tomorrow evening")
    await customer.say("yes")
    await customer.open("CUSTOMER_NOT_REACHABLE")  # 1 message, then handed over with 1 more
    await customer.say("I want to talk to a person")
    async with sessions.begin() as session:
        session.add(
            AiCall(
                conversation_id=customer.id,
                model="qwen/qwen3.8-27b",
                input_tokens=1_000_000,
                output_tokens=0,
                milliseconds=1,
            )
        )
        now = datetime.now(UTC)
        await session.execute(update(Ndr).values(attempted_at=now - timedelta(minutes=10)))
    async with sessions() as session:
        cost = (await read_metrics(session, Scope(customer.world.tenant.id), now, 7))["cost"]
        none = (await read_metrics(session, Scope(1, brand="Nope"), now, 7))["cost"]
    assert cost["messages"] == pytest.approx(5 * costs.MESSAGE)
    assert cost["ai"] == pytest.approx(0.80 * 93)
    assert cost["per_rescue"] == pytest.approx(cost["messages"] + cost["ai"])
    assert cost["per_rescue_with_desk"] == pytest.approx(cost["per_rescue"] + costs.HANDOVER)
    assert none["per_rescue"] is None
