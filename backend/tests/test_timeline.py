"""Phase 4: the TMS holds each confirmed outcome once, and the timeline explains it."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from test_conversations import ADDRESS, customer  # noqa: F401

from app.config import get_settings
from app.models import Conversation, Ndr, Tenant, TmsWrite
from app.security import chat_token
from app.timeline import read_timeline


async def timeline(customer) -> list:  # noqa: F811
    async with customer.sessions() as session:
        return await read_timeline(session, customer.world.tenant.id, customer.awb)


async def kinds(customer) -> list[str]:  # noqa: F811
    return [e.kind for e in await timeline(customer)]


async def desk_writes(customer, action: str, body: dict) -> None:  # noqa: F811
    """Someone changes the shipment without us."""
    r = await customer.world.http.post(
        f"/v1/shipments/{customer.awb}/{action}",
        json=body,
        headers={"Authorization": f"Bearer {customer.key}"},
    )
    r.raise_for_status()


async def make_due(sessions) -> None:
    async with sessions.begin() as session:
        past = datetime.now(UTC) - timedelta(minutes=1)
        await session.execute(update(TmsWrite).values(next_attempt_at=past))


async def test_the_timeline_alone_explains_a_reschedule(customer):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("tomorrow evening")
    await customer.world.fault("error", when="after", writes_only=True, times=1)
    await customer.say("Yes, correct")
    entries = await timeline(customer)
    assert [e.kind for e in entries if e.kind != "message"] == [
        "delivery_failed", "started", "understood", "proposed", "understood", "confirmed",
        "write_sent", "write_succeeded", "resolved",
    ]  # fmt: skip
    assert [e.actor for e in entries if e.kind == "message"] == [
        "agent", "customer", "agent", "customer", "agent",
    ]  # fmt: skip
    detail = {e.kind: e.detail for e in entries}
    assert detail["proposed"] == "Deliver on 2026-12-22, evening"
    assert detail["confirmed"] == "“Yes, correct” to: Deliver on 2026-12-22, evening"
    assert '"date": "2026-12-22"' in detail["write_sent"]
    assert "status 500" in detail["write_succeeded"]
    understood = next(e for e in entries if e.kind == "understood")
    assert understood.detail == "day 2026-12-22, slot evening. Read by rules."


async def test_a_fast_tms_clock_does_not_mix_up_the_order(customer):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    async with customer.sessions.begin() as session:
        later = datetime.now(UTC) + timedelta(minutes=1)
        await session.execute(update(Ndr).values(attempted_at=later))
    assert (await kinds(customer))[:2] == ["delivery_failed", "started"]


async def test_the_desk_booked_another_slot_first(customer):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("tomorrow evening")
    await desk_writes(customer, "reattempt", {"date": "2026-12-23", "slot": "morning"})
    reply = await customer.say("yes")
    assert "Done" not in reply and "our team" in reply
    assert customer.events == ["REATTEMPT_SCHEDULED"]
    assert customer.shipment["next_attempt"] == {"date": "2026-12-23", "slot": "morning"}
    assert (await customer.chat()).handoff_reason == "tms_shipment_changed"
    rejected = next(e for e in await timeline(customer) if e.kind == "write_rejected")
    assert "REATTEMPT_SCHEDULED for 2026-12-23, morning" in rejected.detail


async def test_the_desk_booked_the_same_slot_first(customer):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("tomorrow evening")
    await desk_writes(customer, "reattempt", {"date": "2026-12-22", "slot": "evening"})
    assert "Done" in await customer.say("yes")
    assert customer.events == ["REATTEMPT_SCHEDULED"]
    assert "write_sent" not in await kinds(customer)


async def test_no_reattempt_after_a_return(customer):  # noqa: F811
    await customer.open("ADDRESS_ISSUE")
    await customer.say("tomorrow evening")
    await customer.say(ADDRESS)
    await desk_writes(customer, "rto", {})
    await customer.say("yes")
    assert customer.events == ["RTO_CONFIRMED"]
    assert (await customer.chat()).state == "needs_human"


async def test_a_desk_change_during_an_outage_is_not_overwritten(customer):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("tomorrow evening")
    await customer.world.fault("error", times=99)
    await customer.say("yes")
    await customer.world.clear_faults()
    await desk_writes(customer, "reattempt", {"date": "2026-12-23", "slot": "morning"})
    await make_due(customer.sessions)
    await customer.agent.finish_waiting_proposals()
    assert customer.events == ["REATTEMPT_SCHEDULED"]
    assert customer.shipment["next_attempt"]["slot"] == "morning"
    seen = await kinds(customer)
    assert seen.index("write_waiting") < seen.index("write_rejected")


async def test_only_the_failed_half_is_retried(customer):  # noqa: F811
    await customer.open("ADDRESS_ISSUE")
    await customer.say("tomorrow evening")
    await customer.say(ADDRESS)
    await customer.world.fault("error", path_contains="reattempt", times=99)
    assert "saved your request" in await customer.say("yes")
    assert customer.events == ["ADDRESS_UPDATED"]

    await customer.world.clear_faults()
    await make_due(customer.sessions)
    await customer.agent.finish_waiting_proposals()
    assert customer.events == ["ADDRESS_UPDATED", "REATTEMPT_SCHEDULED"]
    assert (await customer.chat()).state == "resolved"


async def test_a_refused_half_goes_to_a_person_with_the_saved_half_told(customer):  # noqa: F811
    await customer.open("ADDRESS_ISSUE")
    await customer.say("tomorrow evening")
    await customer.say(ADDRESS)
    async with customer.sessions.begin() as session:  # a date the TMS refuses
        await session.execute(
            text(
                "UPDATE proposals SET actions = jsonb_set(actions, '{1,payload,slot}', '\"noon\"')"
            )
        )
    # The slot check runs on our side first, so make the agent accept it.
    reply = await _confirm_anything(customer)
    assert "address" in reply.lower() and "our team" in reply
    assert customer.events == ["ADDRESS_UPDATED"]
    chat = await customer.chat()
    assert (chat.outcome, chat.handoff_reason) == ("address_update", "tms_bad_slot")


async def _confirm_anything(customer) -> str:  # noqa: F811
    from app.agent import calendar

    original = calendar.is_bookable
    calendar.is_bookable = lambda *_: True
    try:
        return await customer.say("yes")
    finally:
        calendar.is_bookable = original


async def test_every_ending_is_in_the_timeline(customer):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("STOP")
    assert {"opted_out", "write_succeeded"} <= set(await kinds(customer))

    await customer.open("CUSTOMER_NOT_REACHABLE")
    for _ in range(2):
        customer.clock["now"] += timedelta(minutes=61)
        await customer.agent.nudge_silent()
    entries = await timeline(customer)
    assert "reminded" in [e.kind for e in entries]
    assert (entries[-1].kind, entries[-1].detail) == ("handed_over", "no reply")


async def test_events_cannot_be_changed_or_deleted(customer):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    for statement in ("UPDATE events SET kind = 'x'", "DELETE FROM events"):
        with pytest.raises(DBAPIError, match="append-only"):
            async with customer.sessions.begin() as session:
                await session.execute(text(statement))


async def test_outreach_skips_what_the_desk_already_solved(customer):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    async with customer.sessions.begin() as session:  # as if we had never contacted them
        for table in ("messages", "conversations"):
            await session.execute(text(f"DELETE FROM {table}"))
        await session.execute(update(Ndr).values(attempted_at=customer.clock["now"]))
        connected = customer.clock["now"] - timedelta(days=1)
        await session.execute(update(Tenant).values(created_at=connected))
    await desk_writes(customer, "rto", {})
    await customer.agent.start_outreach(customer.world.tenant.id)
    async with customer.sessions() as session:
        chat = await session.scalar(select(Conversation))
    assert (chat.state, chat.outcome) == ("closed", "already_handled")
    assert (await timeline(customer))[-1].kind == "skipped"


async def test_outreach_contacts_open_shipments_once(customer):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    async with customer.sessions.begin() as session:
        for table in ("messages", "conversations"):
            await session.execute(text(f"DELETE FROM {table}"))
        await session.execute(update(Ndr).values(attempted_at=customer.clock["now"]))
        connected = customer.clock["now"] - timedelta(days=1)
        await session.execute(update(Tenant).values(created_at=connected))
    for _ in range(2):
        await customer.agent.start_outreach(customer.world.tenant.id)
    async with customer.sessions() as session:
        chat = await session.scalar(select(Conversation))
        count = await session.scalar(text("SELECT count(*) FROM messages"))
    assert (chat.source, chat.state, count) == ("outreach", "collecting", 1)


async def test_outreach_leaves_failures_from_before_we_connected(customer):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    async with customer.sessions.begin() as session:
        for table in ("messages", "conversations"):
            await session.execute(text(f"DELETE FROM {table}"))
        await session.execute(update(Ndr).values(attempted_at=customer.clock["now"]))
        connected = customer.clock["now"] + timedelta(minutes=1)
        await session.execute(update(Tenant).values(created_at=connected))
    await customer.agent.start_outreach(customer.world.tenant.id)
    async with customer.sessions() as session:
        assert await session.scalar(select(Conversation)) is None


async def test_only_demo_chats_show_their_timeline(customer, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "demo_enabled", True)
    await customer.open("CUSTOMER_NOT_REACHABLE")
    url = f"/api/demo/timeline/{chat_token(customer.id)}"
    assert (await customer.api.get(url)).status_code == 404
    async with customer.sessions.begin() as session:
        await session.execute(update(Conversation).values(source="demo"))
    r = await customer.api.get(url)
    assert r.status_code == 200 and r.json()[0]["title"] == "Delivery attempt 2 failed"
