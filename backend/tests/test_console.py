"""Phase 6: the team can find a chat, take over, fix it and hand it back, and trust the numbers."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select, update
from test_conversations import MONDAY, customer  # noqa: F401
from test_timeline import desk_writes, make_due

from app import desk
from app.agent.calendar import IST
from app.config import get_settings
from app.metrics import Scope, read_metrics
from app.models import Ndr, TmsWrite
from app.safety import Throttle


class Desk:
    """A logged-in team member using the console's API."""

    def __init__(self, customer, name: str) -> None:  # noqa: F811
        self.customer, self.name, self.cookie = customer, name, ""

    async def login(self) -> "Desk":
        r = await self.customer.api.post(
            "/api/login", json={"name": self.name, "password": "a long password"}
        )
        self.cookie = r.cookies["desk"]
        self.customer.api.cookies.clear()
        return self

    async def get(self, path: str, **params):
        return await self.customer.api.get(
            f"/api{path}", params=params, headers={"Cookie": f"desk={self.cookie}"}
        )

    async def post(self, path: str, **body):
        return await self.customer.api.post(
            f"/api{path}", json=body, headers={"Cookie": f"desk={self.cookie}"}
        )

    async def chat(self, step: str, **body):
        return await self.post(f"/conversations/{self.customer.id}/{step}", **body)

    async def shipment(self) -> dict:
        async with self.customer.sessions() as session:
            ndr_id = await session.scalar(select(Ndr.id).where(Ndr.awb == self.customer.awb))
        return (await self.get(f"/shipments/{ndr_id}")).json()


@pytest.fixture
async def fatima(customer, monkeypatch):  # noqa: F811
    from app import main

    main.app.state.poll_tenant_id = customer.world.tenant.id
    monkeypatch.setattr(desk, "attempts", Throttle(100, 60))
    monkeypatch.setattr(get_settings(), "console_password", SecretStr("a long password"))
    return await Desk(customer, "Fatima").login()


SLOT = {"action": "reattempt", "date": "2026-12-22", "slot": "evening"}
OTHER_SLOT = {"action": "reattempt", "date": "2026-12-23", "slot": "morning"}


async def test_everything_needs_a_login(customer):  # noqa: F811
    from app.console import router

    checked = 0
    for route in router.routes:
        path = route.path.replace("{ndr_id}", "1").replace("{conversation_id}", "x")
        for method in route.methods:
            r = await customer.api.request(method, path, json={})
            assert r.status_code == 401, path
            checked += 1
    assert checked >= 13


async def test_take_over_fix_and_hand_back(customer, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("I want to talk to a person")
    listed = (await fatima.get("/shipments", group="needs_human")).json()
    assert [r["awb"] for r in listed["rows"]] == [customer.awb]
    assert listed["rows"][0]["last_sender"] == "agent"

    assert (await fatima.chat("messages", text="hi")).status_code == 409  # not hers yet
    assert (await fatima.chat("takeover")).status_code == 200
    assert (await fatima.chat("messages", text="Hello, Fatima here")).status_code == 200
    assert await customer.say("tomorrow evening") == ""  # the agent stays silent
    await customer.agent.nudge_silent()

    r = await fatima.chat("changes", **SLOT)
    assert r.json() == {"status": "succeeded", "error_code": None}
    assert customer.events == ["REATTEMPT_SCHEDULED"]
    seen = await fatima.shipment()
    texts = [m["text"] for m in seen["conversation"]["messages"]]
    assert "Hello, Fatima here" in texts and "22 December, evening" in texts[-1]
    assert seen["booking"]["slot"] == "evening"
    titles = [e["title"] for e in seen["timeline"]]
    assert {"Fatima took over", "Fatima wrote", "Fatima made a change"} <= set(titles)

    assert (await fatima.chat("handback")).status_code == 200
    assert (await customer.chat()).state == "resolved"
    assert await customer.say("thanks") == "Thank you!"  # the agent answers again


async def test_handing_back_an_open_case_continues_the_conversation(customer, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    for _ in range(3):
        await customer.say("asdf qwer")
    await fatima.chat("takeover")
    await fatima.chat("handback")
    chat = await customer.chat()
    assert (chat.state, chat.owner, chat.handoff_reason) == ("collecting", None, None)
    await customer.say("tomorrow evening")
    await customer.say("yes")
    assert customer.events == ["REATTEMPT_SCHEDULED"]


async def test_the_first_person_gets_the_chat(customer, fatima):  # noqa: F811
    ravi = await Desk(customer, "Ravi").login()
    await customer.open("CUSTOMER_NOT_REACHABLE")
    codes = [
        r.status_code for r in await asyncio.gather(*(d.chat("takeover") for d in (fatima, ravi)))
    ]
    assert sorted(codes) == [200, 409]
    winner, loser = (fatima, ravi) if codes[0] == 200 else (ravi, fatima)
    r = await loser.chat("takeover")
    assert r.json()["detail"] == {"code": "owned", "message": f"{winner.name} has this chat."}
    assert (await loser.chat("messages", text="hi")).status_code == 409
    assert (await loser.chat("takeover", force=True)).status_code == 200
    assert (await winner.chat("messages", text="hi")).status_code == 409


async def test_a_takeover_cancels_an_open_proposal(customer, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("tomorrow evening")
    await fatima.chat("takeover")
    assert await customer.say("yes") == "" and customer.events == []


async def test_changing_a_booked_slot_needs_a_clear_decision(customer, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("tomorrow evening")
    await customer.say("yes")
    await customer.say("make it Wednesday morning instead")
    await fatima.chat("takeover")
    assert (await fatima.chat("changes", **SLOT)).status_code == 409  # already booked
    r = await fatima.chat("changes", **OTHER_SLOT)
    assert r.json()["detail"]["code"] == "booked" and len(customer.events) == 1
    r = await fatima.chat("changes", **OTHER_SLOT, change_booking=True)
    assert r.json()["status"] == "succeeded"
    assert customer.shipment["next_attempt"] == {"date": "2026-12-23", "slot": "morning"}
    assert len(customer.events) == 2
    # An address can still be corrected, and a return is still possible.
    fixed = {"action": "address", "line1": "Flat 9, Green Park", "pincode": "411021"}
    assert (await fatima.chat("changes", **fixed)).json()["status"] == "succeeded"
    assert customer.shipment["address"]["city"] == "Pune"
    r = await fatima.chat("changes", action="rto", change_booking=True)
    assert r.json()["status"] == "succeeded"
    r = await fatima.chat("changes", **SLOT, change_booking=True)
    assert "going back" in r.json()["detail"]["message"]


async def test_a_refused_change_keeps_the_old_booking(customer, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("tomorrow evening")
    await customer.say("yes")
    await fatima.chat("takeover")
    await desk_writes(customer, "reattempt", {"date": "2026-12-24", "slot": "afternoon"})
    r = await fatima.chat("changes", **OTHER_SLOT, change_booking=True)
    assert r.json() == {"status": "rejected", "error_code": "SHIPMENT_CHANGED"}
    assert customer.shipment["next_attempt"]["slot"] == "afternoon"
    async with customer.sessions() as session:
        states = await session.scalars(select(TmsWrite.status).order_by(TmsWrite.id))
        assert states.all() == ["succeeded", "rejected"]


@pytest.mark.parametrize("kind", ["error", "hang"])
async def test_a_changed_booking_survives_a_lost_response(customer, fatima, kind):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("tomorrow evening")
    await customer.say("yes")
    await fatima.chat("takeover")
    await customer.world.fault(kind, when="after", writes_only=True, times=2)
    r = await fatima.chat("changes", **OTHER_SLOT, change_booking=True)
    assert r.json()["status"] == "succeeded" and len(customer.events) == 2


async def test_a_staff_change_during_an_outage_finishes_once(customer, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await fatima.chat("takeover")
    await customer.world.fault("error", times=99)
    assert (await fatima.chat("changes", **SLOT)).json()["status"] == "pending"
    r = await fatima.chat("changes", **OTHER_SLOT)
    assert "still on its way" in r.json()["detail"]["message"]
    await customer.world.clear_faults()
    await make_due(customer.sessions)
    await customer.agent.finish_waiting_proposals()
    assert customer.events == ["REATTEMPT_SCHEDULED"]
    assert (await customer.chat()).state == "human_active"  # still hers


async def test_staff_follow_the_same_rules(customer, fatima):  # noqa: F811
    await customer.open("ADDRESS_ISSUE")
    await fatima.chat("takeover")

    async def refused(**body) -> str:
        r = await fatima.chat("changes", **body)
        assert r.status_code == 409
        return r.json()["detail"]["message"]

    assert "Sunday" in await refused(**{**SLOT, "date": "2026-12-27"})
    assert "Sunday" in await refused(**{**SLOT, "date": "2026-12-20"})
    address = {"action": "address", "line1": "Flat 9, Green Park", "pincode": "999999"}
    assert "does not deliver" in await refused(**address)
    r = await fatima.chat("changes", **{**SLOT, "date": "2026-99-99"})
    assert r.status_code == 422
    r = await fatima.chat("messages", text="You will get a full refund")
    assert "refund or discount" in r.json()["detail"]["message"]
    assert customer.events == []

    await customer.say("STOP")
    for step in (
        fatima.chat("messages", text="hi"),
        fatima.chat("takeover"),
        fatima.chat("changes", **SLOT),
    ):
        assert (await step).status_code == 409
    assert customer.events == ["CUSTOMER_OPTED_OUT"]


async def test_finishing_a_chat(customer, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await fatima.chat("takeover")
    await fatima.chat("finish")
    chat = await customer.chat()
    assert (chat.state, chat.outcome, chat.owner) == ("closed", "closed_by_team", None)


async def test_phones_stay_hidden_until_asked(customer, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    seen = await fatima.shipment()
    assert "9000000000" not in str(seen) and seen["phone_ending"] == "0000"
    r = await fatima.post(f"/shipments/{seen['id']}/phone")
    assert r.json() == {"phone": "9000000000"}
    assert (await fatima.shipment())["timeline"][-1]["title"] == "Fatima viewed the phone number"


async def test_list_filters_search_and_pages(customer, fatima, sessions):  # noqa: F811
    from app.tms.ingest import load_all

    await customer.open("COD_NOT_READY", "ta")
    await load_all(sessions, customer.world.client, customer.world.tenant.id)

    async def rows(**params):
        return (await fatima.get("/shipments", **params)).json()

    everything = await rows()
    assert everything["total"] == len(customer.world.tms.ndrs) == 4
    assert everything["counts"] == {"not_contacted": 3, "active": 1}
    for match in (
        {"q": customer.awb.lower()},
        {"q": "asha"},
        {"language": "ta", "group": "active"},
        {"source": "eval"},
    ):
        assert [r["awb"] for r in (await rows(**match))["rows"]] == [customer.awb], match
    assert (await rows(q="%"))["total"] == 0  # % is not a wildcard here
    assert (await rows(page=2))["rows"] == []
    options = (await fatima.get("/filters")).json()
    assert "Wakefit" in options["brands"] and "COD_NOT_READY" in options["reasons"]


async def test_starting_a_chat_by_hand(customer, fatima, sessions):  # noqa: F811
    from app.tms.ingest import load_all

    await load_all(sessions, customer.world.client, customer.world.tenant.id)
    row = (await fatima.get("/shipments", group="not_contacted")).json()["rows"][0]
    for _ in range(2):
        r = await fatima.post(f"/shipments/{row['id']}/contact")
        assert r.status_code == 200, r.text
    seen = (await fatima.get(f"/shipments/{row['id']}")).json()
    assert seen["conversation"]["state"] == "collecting"


async def test_metrics_match_the_database(customer, fatima, sessions):  # noqa: F811
    async def play(reason, *says):
        await customer.open(reason)
        for line in says:
            await customer.say(line)

    await play("CUSTOMER_NOT_REACHABLE", "tomorrow evening", "yes")
    await play("COD_NOT_READY", "can I pay online", "yes")
    await play("CUSTOMER_REFUSED", "I never ordered this. Cancel it.", "yes")
    await play("CUSTOMER_NOT_REACHABLE", "STOP")
    await play("CUSTOMER_NOT_REACHABLE")
    # A rescued parcel that is later returned is resolved, but no longer rescued.
    await play("CUSTOMER_NOT_REACHABLE", "tomorrow evening", "yes")
    await fatima.chat("takeover")
    await fatima.chat("changes", action="rto", change_booking=True)

    now = datetime.now(UTC)
    async with sessions.begin() as session:
        await session.execute(update(Ndr).values(attempted_at=now - timedelta(minutes=10)))
    async with sessions() as session:
        tenant = customer.world.tenant.id
        got = await read_metrics(session, Scope(tenant), now, 7)
        none = await read_metrics(session, Scope(tenant, brand="Nope"), now, 7)
        older = await read_metrics(session, Scope(tenant), now + timedelta(days=8), 7)
    current = got["current"]
    assert {k: current[k] for k in ("failed", "contacted", "resolved", "rescued", "opted_out")} == {
        "failed": 6, "contacted": 6, "resolved": 4, "rescued": 2, "opted_out": 1,
    }  # fmt: skip
    assert current["contacted_in_time"] == 6 and 590 < current["seconds_from_failure"] < 660
    assert sum(d["contacted"] for d in got["by_day"]) == 6
    # Only the chat without an answer is pending; the customer who sent STOP is not.
    assert current["pending"] == 1
    assert sum(t["rescued"] for t in got["trend"]) == 2
    assert [590 < t["seconds"] < 660 for t in got["trend"]] == [True]
    async with sessions() as session:
        one_day = await read_metrics(session, Scope(tenant), now, 1)
    india = (now - timedelta(minutes=10)).astimezone(IST)
    assert [t["at"] for t in one_day["trend"]] == [india.strftime("%Y-%m-%d %H")]
    assert sum(r["rescued"] for r in got["by_reason"]) == 2
    assert got["previous"] is None
    assert none["current"]["contacted"] == 0 and none["current"]["seconds_from_failure"] is None
    assert older["current"]["contacted"] == 0 and older["previous"]["contacted"] == 6
    assert (await fatima.get("/metrics", days=7)).json()["current"]["contacted"] == 6


async def test_live_updates_notice_a_change(customer, fatima, sessions):  # noqa: F811
    from app.console import Pulse

    await customer.open("CUSTOMER_NOT_REACHABLE")
    pulse = Pulse()
    first = await pulse.read(sessions)
    pulse._at = 0
    assert await pulse.read(sessions) == first
    await customer.say("hello")
    pulse._at = 0
    assert await pulse.read(sessions) != first


async def test_booking_choices_never_include_a_sunday(fatima):
    options = (await fatima.get("/slots")).json()
    assert options and all(datetime.fromisoformat(o["date"]).weekday() != 6 for o in options)


async def test_the_console_shows_how_failures_arrive(customer, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    async with customer.sessions.begin() as session:
        await session.execute(update(Ndr).values(attempted_at=datetime.now(UTC), found_by="poll"))
    seen = (await fatima.get("/connection")).json()
    assert (seen["by_webhook"], seen["by_polling"], seen["waiting"]) == (0, 1, 0)
    assert seen["registered_at"] is None
