"""The promise of Phase 2: whatever fails, a shipment is never booked twice."""

import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, update

from app.models import Ndr, TmsWrite
from app.tms.ingest import load_all
from app.tms.writes import ConflictingWrite, due_writes, plan_write, send_write
from app.worker import resume_writes


def slot(offset: int = 1, name: str = "evening") -> dict:
    day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=offset)
    if day.weekday() == 6:
        day += timedelta(days=1 if offset < 3 else -1)
    return {"date": day.isoformat(), "slot": name, "note": "chat"}


ADDRESS = {
    "line1": "Flat 302, Shanti Apartments",
    "landmark": "SBI ATM",
    "city": "Pune",
    "pincode": "411021",
}
PAYLOADS = {
    "reattempt": (slot(), "REATTEMPT_SCHEDULED"),
    "address": (ADDRESS, "ADDRESS_UPDATED"),
    "payment-mode": ({"mode": "prepaid"}, "PAYMENT_LINK_SENT"),
    "rto": ({"reason": "not ordered"}, "RTO_CONFIRMED"),
    "opt-out": ({}, "CUSTOMER_OPTED_OUT"),
}


@pytest.fixture
async def ndr(world, sessions) -> Ndr:
    await load_all(sessions, world.client, world.tenant.id)
    async with sessions() as session:
        return await session.scalar(select(Ndr).order_by(Ndr.id).limit(1))


@pytest.fixture
def plan(sessions, ndr):
    async def _plan(action="reattempt", payload=None, request_id="r1") -> TmsWrite:
        payload = PAYLOADS[action][0] if payload is None else payload
        async with sessions.begin() as session:
            return await plan_write(session, ndr, action, payload, request_id=request_id)

    return _plan


async def make_due(sessions) -> None:
    """Stand in for time passing: retries become due and crashed leases expire."""
    async with sessions.begin() as session:
        past = datetime.now(ZoneInfo("UTC")) - timedelta(minutes=1)
        await session.execute(update(TmsWrite).values(next_attempt_at=past, lease_until=None))


@pytest.mark.parametrize("action", PAYLOADS)
@pytest.mark.parametrize(
    ("kind", "when"),
    [
        ("error", "before"),
        ("error", "after"),
        ("hang", "before"),
        ("hang", "after"),
        ("rate_limit", "before"),
    ],
)
async def test_every_write_happens_once_despite_failures(
    world, sessions, ndr, plan, action, kind, when
):
    write = await plan(action)
    await world.fault(kind, when=when, writes_only=True, times=2)
    done = await send_write(sessions, world.registry, write.id)
    assert done.status == "succeeded"
    assert world.events(ndr.awb, PAYLOADS[action][1]) == 1


@pytest.mark.parametrize("action", PAYLOADS)
async def test_reads_the_shipment_when_every_response_is_lost(world, sessions, ndr, plan, action):
    write = await plan(action)
    await world.fault("error", when="after", writes_only=True, times=99)
    done = await send_write(sessions, world.registry, write.id)
    assert done.status == "succeeded"
    assert world.events(ndr.awb, PAYLOADS[action][1]) == 1


async def test_an_outage_leaves_the_write_pending_until_the_tms_returns(world, sessions, ndr, plan):
    write = await plan()
    await world.fault("error", times=99)
    assert (await send_write(sessions, world.registry, write.id)).status == "pending"
    assert await due_writes(sessions) == []  # it waits before trying again

    await world.clear_faults()
    await make_due(sessions)
    await resume_writes(sessions, world.registry)
    async with sessions() as session:
        assert (await session.get_one(TmsWrite, write.id)).status == "succeeded"
    assert world.events(ndr.awb, "REATTEMPT_SCHEDULED") == 1


async def test_a_crash_in_the_middle_of_a_write_does_not_book_twice(world, sessions, ndr, plan):
    write = await plan()
    world.client._timeout = 10
    await world.fault("hang", when="after", writes_only=True)
    sending = asyncio.create_task(send_write(sessions, world.registry, write.id))
    async with asyncio.timeout(5):
        while not world.events(ndr.awb, "REATTEMPT_SCHEDULED"):
            await asyncio.sleep(0.01)
    sending.cancel()  # the TMS has booked it, and we die before hearing back
    with pytest.raises(asyncio.CancelledError):
        await sending

    assert await due_writes(sessions) == []  # still leased to the dead worker
    await make_due(sessions)
    assert await due_writes(sessions) == [write.id]
    await resume_writes(sessions, world.registry)
    assert world.events(ndr.awb, "REATTEMPT_SCHEDULED") == 1
    assert world.tms.shipments[ndr.awb]["next_attempt"]["slot"] == "evening"


async def test_two_confirmations_at_once_book_once(world, sessions, ndr, plan):
    writes = await asyncio.gather(*(plan(request_id=f"r{i}") for i in range(5)))
    assert len({w.id for w in writes}) == 1
    await asyncio.gather(*(send_write(sessions, world.registry, w.id) for w in writes))
    assert world.events(ndr.awb, "REATTEMPT_SCHEDULED") == 1


async def test_a_second_different_slot_is_refused(world, sessions, ndr, plan):
    write = await plan()
    await send_write(sessions, world.registry, write.id)
    with pytest.raises(ConflictingWrite) as error:
        await plan(payload=slot(2, "morning"), request_id="r2")
    assert (error.value.write_id, error.value.payload) == (write.id, slot())
    assert world.events(ndr.awb, "REATTEMPT_SCHEDULED") == 1


async def test_a_rejected_slot_can_be_corrected(world, sessions, ndr, plan):
    bad = await plan(payload={"date": "2020-01-01", "slot": "morning"})
    rejected = await send_write(sessions, world.registry, bad.id)
    assert (rejected.status, rejected.error_code) == ("rejected", "BAD_DATE")
    good = await plan(request_id="r2")
    assert (await send_write(sessions, world.registry, good.id)).status == "succeeded"
    assert world.events(ndr.awb, "REATTEMPT_SCHEDULED") == 1


async def test_an_address_can_be_corrected_twice(world, sessions, ndr, plan):
    first = await plan("address")
    second = await plan("address", {**ADDRESS, "line1": "Plot 9, Lane 4"}, "r2")
    for write in (first, second):
        await send_write(sessions, world.registry, write.id)
    assert world.tms.shipments[ndr.awb]["address"]["line1"] == "Plot 9, Lane 4"


async def test_a_finished_write_is_not_sent_again(world, sessions, plan):
    write = await plan()
    await send_write(sessions, world.registry, write.id)
    before = world.tms.calls_in_window
    await send_write(sessions, world.registry, write.id)
    assert world.tms.calls_in_window == before
