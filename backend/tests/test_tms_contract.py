"""What we rely on from the TMS, checked against the fake or the real sandbox.

By default this runs on the fake. To check that the fake still matches reality:

    TMS_LIVE=1 pytest tests/test_tms_contract.py

The live run needs TMS_API_KEY in .env. It takes a minute or two, because the
sandbox allows 30 requests a minute.
"""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.config import get_settings
from fake_tms.server import create_app

LIVE = os.environ.get("TMS_LIVE") == "1"


class Tms:
    """Test client that waits out rate limits and the sandbox's random 500s."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self.http = http

    async def send(self, method: str, path: str, body=None, key=None) -> httpx.Response:
        headers = {"Idempotency-Key": key} if key else {}
        for _ in range(8):
            r = await self.http.request(method, path, json=body, headers=headers)
            if r.status_code == 429:
                await asyncio.sleep(int(r.headers["retry-after"]) + 1)
            elif r.status_code < 500:
                return r
        raise AssertionError(f"{method} {path} kept failing")

    async def new_awb(self) -> str:
        body = {"reason_code": "ADDRESS_ISSUE", "language": "ta", "customer_name": "Contract Test"}
        r = await self.send("POST", "/v1/sandbox/ndr", body)
        assert r.status_code == 201
        return r.json()["awb"]

    async def write(self, awb: str, action: str, body: dict, key: str | None = None):
        return await self.send("POST", f"/v1/shipments/{awb}/{action}", body, key or new_key())

    async def shipment(self, awb: str) -> dict:
        return (await self.send("GET", f"/v1/shipments/{awb}")).json()

    async def ndr_status(self, awb: str) -> str:
        return (await self.send("GET", f"/v1/ndr?awb={awb}")).json()["data"][0]["status"]


def new_key() -> str:
    return f"contract-{uuid.uuid4()}"


def today_in_india() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def delivery_days() -> list[str]:
    """Allowed dates from tomorrow on, without Sunday. Always at least two."""
    days = [today_in_india() + timedelta(days=n) for n in (1, 2, 3)]
    return [d.isoformat() for d in days if d.weekday() != 6]


def events(shipment: dict, name: str) -> list[dict]:
    return [e for e in shipment["timeline"] if e["event"] == name]


ADDRESS = {
    "line1": "Flat 302, Shanti Apartments",
    "landmark": "SBI ATM",
    "city": "Pune",
    "pincode": "411021",
}


@pytest.fixture
async def tms() -> AsyncIterator[Tms]:
    settings = get_settings()
    if LIVE:
        client = httpx.AsyncClient(base_url=settings.tms_base_url, timeout=30)
    else:
        transport = httpx.ASGITransport(create_app(seed_count=120, rate_limit=1000))
        client = httpx.AsyncClient(transport=transport, base_url="http://tms")
    async with client:
        if LIVE:
            key = settings.tms_api_key.get_secret_value()
        else:
            key = (await client.post("/v1/sandbox/tenants", json={"name": "t"})).json()["api_key"]
        client.headers["Authorization"] = f"Bearer {key}"
        yield Tms(client)


async def test_pages_are_capped_at_50(tms: Tms):
    body = (await tms.send("GET", "/v1/ndr?status=open&page=1&per_page=200")).json()
    assert len(body["data"]) == body["per_page"] == 50
    assert body["next_page"] == 2


async def test_a_key_makes_a_reattempt_safe_to_repeat(tms: Tms):
    awb, key, days = await tms.new_awb(), new_key(), delivery_days()
    first = await tms.write(awb, "reattempt", {"date": days[0], "slot": "evening"}, key)
    # Different data with the same key returns the first answer and changes nothing.
    second = await tms.write(awb, "reattempt", {"date": days[1], "slot": "morning"}, key)
    assert first.json() == second.json()

    ship = await tms.shipment(awb)
    assert ship["next_attempt"] == {"date": days[0], "slot": "evening"}
    assert len(events(ship, "REATTEMPT_SCHEDULED")) == 1
    assert await tms.ndr_status(awb) == "closed"


async def test_a_new_key_books_a_second_reattempt(tms: Tms):
    awb, days = await tms.new_awb(), delivery_days()
    await tms.write(awb, "reattempt", {"date": days[0], "slot": "evening"})
    await tms.write(awb, "reattempt", {"date": days[1], "slot": "morning"})
    ship = await tms.shipment(awb)
    assert ship["next_attempt"] == {"date": days[1], "slot": "morning"}
    assert len(events(ship, "REATTEMPT_SCHEDULED")) == 2


async def test_a_key_reused_on_another_shipment_does_nothing_there(tms: Tms):
    first, second, key = await tms.new_awb(), await tms.new_awb(), new_key()
    await tms.write(first, "rto", {"reason": "test"}, key)
    r = await tms.write(second, "rto", {"reason": "test"}, key)
    assert r.status_code == 200
    assert r.json()["awb"] == first  # looks like success, but for the wrong shipment
    assert (await tms.shipment(second))["status"] == "NDR"


async def test_bad_reattempts_are_rejected(tms: Tms):
    awb = await tms.new_awb()
    days_to_sunday = 6 - today_in_india().weekday()
    sunday = (today_in_india() + timedelta(days=days_to_sunday)).isoformat()
    for body, code in (
        ({"date": "2020-01-01", "slot": "morning"}, "BAD_DATE"),
        ({"date": delivery_days()[0], "slot": "night"}, "BAD_SLOT"),
        # The TMS checks the 3-day window first, then Sunday.
        ({"date": sunday, "slot": "morning"}, "SUNDAY" if days_to_sunday <= 3 else "BAD_DATE"),
    ):
        r = await tms.write(awb, "reattempt", body)
        assert (r.status_code, r.json()["error"]["code"]) == (422, code)


async def test_address_update_leaves_the_ndr_open(tms: Tms):
    awb = await tms.new_awb()
    assert (await tms.write(awb, "address", ADDRESS)).status_code == 200
    ship = await tms.shipment(awb)
    assert ship["address"] == ADDRESS
    assert (ship["status"], await tms.ndr_status(awb)) == ("NDR", "open")


async def test_rejected_addresses_do_not_use_up_the_key(tms: Tms):
    awb, key = await tms.new_awb(), new_key()
    for pincode, code in (("41102", "BAD_PINCODE"), ("999999", "NOT_SERVICEABLE")):
        r = await tms.write(awb, "address", {**ADDRESS, "pincode": pincode}, key)
        assert (r.status_code, r.json()["error"]["code"]) == (422, code)
    assert (await tms.write(awb, "address", ADDRESS, key)).json()["address"] == ADDRESS


async def test_line1_needs_five_characters(tms: Tms):
    awb = await tms.new_awb()
    r = await tms.write(awb, "address", {**ADDRESS, "line1": "B-17"})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "BAD_ADDRESS")
    assert (await tms.write(awb, "address", {**ADDRESS, "line1": "B-171"})).status_code == 200


async def test_pincode_lookup(tms: Tms):
    for pincode, valid, serviceable in (
        ("560038", True, True),
        ("41102", False, False),
        ("999999", True, False),
    ):
        body = (await tms.send("GET", f"/v1/pincodes/{pincode}")).json()
        assert body == {"pincode": pincode, "valid": valid, "serviceable": serviceable}


async def test_prepaid_sends_a_link_and_leaves_the_ndr_open(tms: Tms):
    awb = await tms.new_awb()
    body = (await tms.write(awb, "payment-mode", {"mode": "prepaid"})).json()
    assert body["payment_mode"] == "PREPAID_PENDING"
    assert body["payment_link"].endswith(awb)
    assert await tms.ndr_status(awb) == "open"


async def test_rto_does_not_stop_a_later_reattempt(tms: Tms):
    awb = await tms.new_awb()
    await tms.write(awb, "rto", {"reason": "not ordered"})
    assert await tms.ndr_status(awb) == "closed"
    await tms.write(awb, "reattempt", {"date": delivery_days()[0], "slot": "morning"})
    assert (await tms.shipment(awb))["status"] == "REATTEMPT_SCHEDULED"


async def test_opt_out_blocks_later_writes(tms: Tms):
    awb = await tms.new_awb()
    assert (await tms.write(awb, "opt-out", {})).json()["opted_out"] is True
    r = await tms.write(awb, "reattempt", {"date": delivery_days()[0], "slot": "morning"})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "OPTED_OUT")


async def test_unknown_shipment_and_bad_key(tms: Tms):
    assert (await tms.send("GET", "/v1/shipments/NOPE")).status_code == 404
    tms.http.headers["Authorization"] = "Bearer wrong"
    assert (await tms.send("GET", "/v1/ndr")).status_code == 401


async def test_a_booked_shipment_can_still_be_corrected_or_returned(tms: Tms):
    awb = await tms.new_awb()
    assert (
        await tms.write(awb, "reattempt", {"date": delivery_days()[0], "slot": "morning"})
    ).status_code == 200
    assert (await tms.write(awb, "address", ADDRESS)).status_code == 200
    ship = await tms.shipment(awb)
    assert ship["status"] == "REATTEMPT_SCHEDULED" and ship["next_attempt"]
    assert (await tms.write(awb, "payment-mode", {"mode": "prepaid"})).status_code == 200
    assert (await tms.shipment(awb))["status"] == "REATTEMPT_SCHEDULED"
    assert (await tms.write(awb, "rto", {"reason": "test"})).status_code == 200
    assert (await tms.shipment(awb))["status"] == "RTO_CONFIRMED"
