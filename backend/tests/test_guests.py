"""Guests can try everything on demo chats, and learn nothing about other customers."""

import json

import pytest
from sqlalchemy import update
from test_console import SLOT, Desk, fatima  # noqa: F401
from test_conversations import customer  # noqa: F401

from app import desk
from app.config import get_settings
from app.models import Conversation, Ndr
from app.safety import Throttle


@pytest.fixture
async def guest(customer, fatima, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "demo_enabled", True)
    monkeypatch.setattr(desk, "new_guests", Throttle(100, 60))
    return await enter(customer)


async def enter(customer) -> Desk:  # noqa: F811
    visitor = Desk(customer, "")
    r = await customer.api.post("/api/guest")
    visitor.name, visitor.cookie = r.json()["name"], r.cookies["desk"]
    customer.api.cookies.clear()
    return visitor


def without(value, names: set[str]):
    if isinstance(value, list):
        return [without(v, names) for v in value]
    if isinstance(value, dict):
        return {k: without(v, names) for k, v in value.items() if k not in names}
    return value


async def set_source(customer, source: str) -> None:  # noqa: F811
    async with customer.sessions.begin() as session:
        await session.execute(update(Conversation).values(source=source))


async def test_a_guest_can_work_on_a_demo_chat(customer, guest):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await customer.say("I want to talk to a person")
    await set_source(customer, "demo")
    seen = await guest.shipment()
    assert (seen["customer_name"], seen["read_only"], seen["phone_ending"]) == (
        "Asha Rao", False, "",
    )  # fmt: skip
    assert (await guest.chat("takeover")).status_code == 200
    assert (await guest.chat("messages", text="Hello, how can I help?")).status_code == 200
    assert (await guest.chat("changes", **SLOT)).json()["status"] == "succeeded"
    assert (await guest.chat("finish")).status_code == 200


@pytest.mark.parametrize("source", ["outreach", "eval"])
async def test_other_customers_are_private_and_read_only(customer, guest, source):  # noqa: F811
    await customer.open("ADDRESS_ISSUE")
    await customer.say("Flat 302, Shanti Apartments, near Rose Garden, Pune 411021")
    await customer.say("yes")
    await customer.say("this is Asha, call 9876543210 tomorrow evening")
    await set_source(customer, source)

    listed = (await guest.get("/shipments")).json()["rows"]
    seen = await guest.shipment()
    # Random ids and times can contain any digits by chance, so leave them out.
    chance = {"id", "awb", "at", "conversation_id", "attempted_at", "updated_at"}
    everything = json.dumps(without([listed, seen], chance), ensure_ascii=False).lower()
    for secret in ("asha", "rao", "302", "shanti", "rose garden", "411021", "9876543210", "/c/"):
        assert secret not in everything, secret
    assert seen["read_only"] and seen["conversation"]["messages"]
    assert (await guest.get("/shipments", q="Asha")).json()["rows"] == []

    for step, body in (
        ("takeover", {}), ("messages", {"text": "x"}), ("changes", SLOT), ("handback", {}),
        ("finish", {}),
    ):  # fmt: skip
        assert (await guest.chat(step, **body)).status_code == 403, step


async def test_everything_else_is_refused(customer, guest):  # noqa: F811
    from app.console import router

    await customer.open("CUSTOMER_NOT_REACHABLE")
    await set_source(customer, "demo")
    refused = 0
    for route in router.routes:
        if "POST" in route.methods and not route.path.startswith("/api/conversations/"):
            r = await guest.post(route.path.removeprefix("/api").replace("{ndr_id}", "1"))
            assert r.status_code == 403, route.path
            refused += 1
    assert refused >= 3  # phone, contact, brand settings


async def test_a_guest_cannot_take_a_chat_from_the_team(customer, guest, fatima):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    await set_source(customer, "demo")
    await fatima.chat("takeover")
    assert (await guest.chat("takeover", force=True)).status_code == 403
    other = await enter(customer)
    await fatima.chat("handback")
    assert (await guest.chat("takeover")).status_code == 200
    assert (await other.chat("takeover")).status_code == 409  # warned first
    assert (await other.chat("takeover", force=True)).status_code == 200


async def test_the_team_still_sees_everything(customer, guest, fatima):  # noqa: F811
    await customer.open("ADDRESS_ISSUE")
    await set_source(customer, "outreach")
    seen = await fatima.shipment()
    assert (seen["customer_name"], seen["read_only"]) == ("Asha Rao", False)
    assert (await fatima.get("/me")).json() == {"name": "Fatima", "guest": False}


async def test_guests_need_a_demo_server_and_cannot_pose_as_the_team(
    customer, guest, monkeypatch  # noqa: F811
):  # fmt: skip
    body = {"name": "guest 1234", "password": "a long password"}
    assert (await customer.api.post("/api/login", json=body)).status_code == 422
    assert (await guest.get("/me")).json()["guest"] is True
    monkeypatch.setattr(get_settings(), "demo_enabled", False)
    assert (await guest.get("/me")).status_code == 401
    assert (await customer.api.post("/api/guest")).status_code == 404


async def test_shipments_without_a_chat_are_private_too(customer, guest):  # noqa: F811
    await customer.open("CUSTOMER_NOT_REACHABLE")
    async with customer.sessions.begin() as session:
        from sqlalchemy import text

        for table in ("messages", "conversations"):
            await session.execute(text(f"DELETE FROM {table}"))
        await session.execute(update(Ndr).values(customer_name="Om Rao"))
    seen = await guest.shipment()
    assert (seen["customer_name"], seen["read_only"], seen["conversation"]) == ("O•••", True, None)
