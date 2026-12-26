"""Webhooks bring failures in at once, survive a restart, and never replace polling."""

import asyncio
import contextlib

import httpx
import pytest
from sqlalchemy import func, select, text, update

from app.agent.service import Agent
from app.config import get_settings
from app.models import ChatMessage, Conversation, Ndr, Tenant, WebhookEvent
from app.safety import Throttle
from app.security import webhook_token
from app.timeline import read_timeline
from app.tms.ingest import BACKUP_POLL_SECONDS, Poller
from app.webhooks import MAX_ATTEMPTS, Inbox, field_names, find_awbs, register
from app.worker import run_worker

PATH = f"/api/webhooks/tms/{webhook_token()}"


class Live:
    """Our app and the fake TMS, able to call each other."""

    def __init__(self, world, sessions, engine, api, monkeypatch) -> None:
        self.world, self.sessions, self.engine, self.api = world, sessions, engine, api
        self.inbox = Inbox(sessions)
        self.poller = Poller(sessions, world.client, world.tenant.id)
        self.agent = Agent(sessions, world.registry)
        self.monkeypatch = monkeypatch
        self.key = next(iter(world.app.state.tenants))

    async def register(self) -> None:
        await register(self.sessions, self.world.client, self.world.tenant.id, "http://app/")

    async def fail_delivery(self, name: str = "New Customer") -> str:
        body = {"reason_code": "ADDRESS_ISSUE", "language": "en", "customer_name": name}
        r = await self.world.http.post(
            "/v1/sandbox/ndr", json=body, headers={"Authorization": f"Bearer {self.key}"}
        )
        await asyncio.gather(*self.world.app.state.sending)
        return r.json()["awb"]

    async def process(self) -> None:
        async with self.sessions.begin() as session:
            await session.execute(update(WebhookEvent).values(next_attempt_at=func.now()))
        await self.inbox.process(self.world.client, self.poller, self.world.tenant.id)

    async def all(self, model) -> list:
        async with self.sessions() as session:
            return list(await session.scalars(select(model).order_by(model.id)))

    @contextlib.asynccontextmanager
    async def worker(self):
        args = (self.engine, self.sessions, self.world.registry, self.world.client)
        task = asyncio.create_task(run_worker(*args, self.world.tenant.id, self.agent, self.inbox))
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


@pytest.fixture
async def live(make_world, sessions, engine, monkeypatch):
    from app import main

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(main.app), base_url="http://app"
    ) as api:
        world = await make_world(webhook_client=api)
        live = Live(world, sessions, engine, api, monkeypatch)
        state = main.app.state
        state.sessions, state.registry, state.agent = sessions, world.registry, live.agent
        state.poll_client, state.poll_tenant_id = world.client, world.tenant.id
        state.inbox, state.create_again_at = live.inbox, 0
        yield live


async def until(check, seconds: float = 10) -> None:
    async with asyncio.timeout(seconds):
        while not await check():
            await asyncio.sleep(0.05)


async def test_a_failure_becomes_a_chat_without_waiting_for_a_poll(live):
    live.monkeypatch.setattr(get_settings(), "public_url", "http://app")
    live.monkeypatch.setattr(get_settings(), "outreach_enabled", True)
    async with live.worker():

        async def ready() -> bool:
            return len(await live.all(Ndr)) == 3 and bool(live.world.tms.webhooks)

        await until(ready)
        awb = await live.fail_delivery()

        async def contacted() -> bool:
            return len(await live.all(ChatMessage)) == 1

        await until(contacted)  # the next poll is a minute or more away
    (chat,) = await live.all(Conversation)
    assert (chat.source, chat.ndr.awb, chat.ndr.found_by) == ("outreach", awb, "webhook")
    async with live.sessions() as session:
        steps = await read_timeline(session, live.world.tenant.id, awb)
    assert [s.title for s in steps[:3]] == [
        "Delivery attempt 2 failed", "Received by webhook", "Conversation started",
    ]  # fmt: skip


async def test_an_event_received_before_a_restart_is_not_lost(live):
    await live.register()
    awb = await live.fail_delivery()
    assert await live.all(Ndr) == []  # saved as an event only
    live.inbox = Inbox(live.sessions)  # the new process
    await live.process()
    assert [n.awb for n in await live.all(Ndr)] == [awb]
    assert [e.status for e in await live.all(WebhookEvent)] == ["done"]


async def test_repeats_are_merged_and_a_late_repeat_is_harmless(live):
    awb = await live.fail_delivery()
    for _ in range(5):
        await live.api.post(PATH, json={"awb": awb})
    (event,) = await live.all(WebhookEvent)
    assert event.signals == 5
    await live.process()
    await live.api.post(PATH, json={"awb": awb})
    await live.process()
    assert len(await live.all(Ndr)) == 1
    assert [e.status for e in await live.all(WebhookEvent)] == ["done", "done"]


async def test_a_signal_during_processing_is_looked_at_again(live):
    awb = await live.fail_delivery()
    await live.api.post(PATH, json={"awb": awb})
    original = live.world.client.find_ndrs

    async def slow(*args, **kwargs):
        found = await original(*args, **kwargs)
        await live.api.post(PATH, json={"awb": awb})
        return found

    live.monkeypatch.setattr(live.world.client, "find_ndrs", slow)
    await live.process()
    assert [e.status for e in await live.all(WebhookEvent)] == ["waiting"]
    live.monkeypatch.undo()
    await live.process()
    assert [e.status for e in await live.all(WebhookEvent)] == ["done"]


async def test_a_burst_costs_a_few_tms_calls(live):
    await live.register()
    awbs = [await live.fail_delivery(f"Customer {i}") for i in range(40)]
    before = live.world.tms.calls_in_window
    await live.process()
    assert live.world.tms.calls_in_window - before <= 4
    saved = await live.all(Ndr)
    assert {n.awb for n in saved if n.found_by == "webhook"} == set(awbs)


async def test_an_unknown_format_leads_to_an_immediate_poll(live, caplog):
    await live.register()
    live.world.app.state.webhook_body = lambda ndr: {"kind": "x", "secret": ndr["customer"]}
    awb = await live.fail_delivery("Private Person")
    await live.process()
    assert awb in {n.awb for n in await live.all(Ndr)}
    assert "Private Person" not in caplog.text


@pytest.mark.parametrize("raw", ["not json", "", '"text"', "[1, 2]"])
async def test_any_call_to_the_secret_address_is_a_signal(live, raw):
    assert (await live.api.post(PATH, content=raw)).status_code == 202
    assert [e.awb for e in await live.all(WebhookEvent)] == [""]


async def test_a_dropped_event_is_found_by_polling(live):
    await live.register()
    live.world.app.state.drop_webhooks = 1
    awb = await live.fail_delivery()
    assert await live.all(WebhookEvent) == []
    await live.poller.run_once()
    assert {n.awb: n.found_by for n in await live.all(Ndr)}[awb] == "poll"


async def test_forged_calls_cannot_invent_or_change_a_delivery(live):
    awb = await live.fail_delivery("Real Name")
    assert (await live.api.post("/api/webhooks/tms/wrong", json={"awb": awb})).status_code == 404
    forged = {"awb": awb, "customer": {"name": "Forged"}, "extra": [{"awb": "DLVINVENTED"}]}
    await live.api.post(PATH, json=forged)
    for _ in range(MAX_ATTEMPTS):
        await live.process()
    assert [n.customer_name for n in await live.all(Ndr)] == ["Real Name"]
    status = {e.awb: e.status for e in await live.all(WebhookEvent)}
    assert status == {awb: "done", "DLVINVENTED": "gave_up"}


async def test_events_wait_while_the_tms_is_down(live):
    awb = await live.fail_delivery()
    await live.api.post(PATH, json={"awb": awb})
    await live.world.fault("error", times=4)
    await live.process()
    (event,) = await live.all(WebhookEvent)
    assert (event.status, event.attempts) == ("waiting", 1)
    await live.process()
    assert len(await live.all(Ndr)) == 1


async def test_the_address_is_registered_once_and_again_if_it_changes(live):
    await live.register()
    await live.register()
    assert live.world.tms.webhooks == [f"http://app{PATH}"]
    await register(live.sessions, live.world.client, live.world.tenant.id, "https://new.example")
    assert len(live.world.tms.webhooks) == 2


async def test_polling_slows_down_only_after_registration(live):
    from app import worker

    live.monkeypatch.setattr(worker.asyncio, "sleep", lambda _, real=asyncio.sleep: real(0))
    await live.world.fault("error", times=4, path_contains="webhooks")
    assert live.poller.seconds < BACKUP_POLL_SECONDS
    args = (live.sessions, live.world.client, live.poller, live.world.tenant.id, "http://app")
    await worker._keep_registered(*args)
    assert live.poller.seconds == BACKUP_POLL_SECONDS
    assert len(live.world.tms.webhooks) == 1


def test_shipment_numbers_are_found_in_likely_shapes():
    assert find_awbs({"awb": "DLV1"}) == {"DLV1"}
    assert find_awbs({"data": [{"ndr": {"AWB_Number": "DLV2"}}, {"waybill": "DLV3"}]}) == {
        "DLV2",
        "DLV3",
    }
    assert find_awbs({"awb": "../../x", "other": "DLV4"}) == set()
    assert field_names({"a": {"b": "private"}, "98765 43210": 1}) == ["a", "b"]


# The demo needs new deliveries too


async def start_demo(live, reason="ADDRESS_ISSUE", language="en"):
    from app import chat

    live.monkeypatch.setattr(get_settings(), "demo_enabled", True)
    live.monkeypatch.setattr(chat, "new_demos", Throttle(100, 60))
    return await live.api.post(
        "/api/demo/conversations", json={"reason": reason, "language": language, "name": "Asha"}
    )


async def age_deliveries(live) -> None:
    await live.poller.run_once()
    async with live.sessions.begin() as session:
        await session.execute(text("UPDATE ndrs SET attempted_at = now() - interval '3 days'"))
        await session.execute(update(Ndr).values(reason_code="ADDRESS_ISSUE"))


async def test_the_demo_creates_a_delivery_when_the_tms_can(live):
    assert (await start_demo(live)).json()["existing"] is False


async def test_the_demo_uses_different_existing_deliveries_when_creating_fails(live):
    await age_deliveries(live)
    await live.world.fault("error", times=100, path_contains="sandbox")
    shipment = live.world.tms.shipments[live.world.tms.ndrs[0]["awb"]]
    shipment["status"] = "RTO_CONFIRMED"  # solved by the desk, so not usable
    answers = await asyncio.gather(start_demo(live), start_demo(live))
    assert [a.json()["existing"] for a in answers] == [True, True]
    chats = await live.all(Conversation)
    assert len({c.ndr.awb for c in chats}) == 2
    assert {c.source for c in chats} == {"demo"}
    assert shipment["awb"] not in {c.ndr.awb for c in chats}
    assert (await start_demo(live)).status_code == 503  # none left


async def test_a_demo_chat_stays_a_demo_when_outreach_was_faster(live):
    original = live.world.client.create_test_ndr

    async def slow(*args):
        event = await original(*args)
        async with live.sessions.begin() as session:
            await session.execute(text("UPDATE tenants SET created_at = now() - interval '1 day'"))
        await live.inbox.save({event["awb"]})
        await live.process()
        await live.agent.start_outreach(live.world.tenant.id)
        return event

    live.monkeypatch.setattr(live.world.client, "create_test_ndr", slow)
    assert (await start_demo(live)).status_code == 200
    (chat,) = await live.all(Conversation)
    assert chat.source == "demo"
    assert len(await live.all(ChatMessage)) == 1


async def test_tenant_remembers_the_registration(live):
    await live.register()
    async with live.sessions() as session:
        tenant = await session.get_one(Tenant, live.world.tenant.id)
    assert tenant.webhook_registered_at is not None
