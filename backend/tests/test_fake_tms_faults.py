"""The fake must be able to produce every failure we need to survive."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import httpx
import pytest

from fake_tms.server import create_app

NOW = datetime(2026, 12, 24, 6, 0, 20, tzinfo=UTC)


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(seed_count=1, now=lambda: NOW)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://tms"
    ) as client:
        tenant = (await client.post("/v1/sandbox/tenants", json={"name": "t"})).json()
        client.headers["Authorization"] = f"Bearer {tenant['api_key']}"
        yield client


async def first_awb(http: httpx.AsyncClient) -> str:
    return (await http.get("/v1/ndr")).json()["data"][0]["awb"]


async def status_of(http: httpx.AsyncClient, awb: str) -> str:
    return (await http.get(f"/v1/shipments/{awb}")).json()["status"]


@pytest.mark.parametrize("kind", ["error", "hang"])
@pytest.mark.parametrize(("when", "status"), [("before", "NDR"), ("after", "RTO_CONFIRMED")])
async def test_write_faults_happen_before_or_after_the_work(http, kind, when, status):
    awb = await first_awb(http)
    fault = {"kind": kind, "when": when, "seconds": 0, "writes_only": True}
    await http.post("/_fake/faults", json=fault)

    headers = {"Idempotency-Key": "k"}
    lost = await http.post(f"/v1/shipments/{awb}/rto", json={}, headers=headers)
    assert lost.status_code == 500
    assert await status_of(http, awb) == status

    # Retrying with the same key succeeds, and the work is done exactly once.
    assert (
        await http.post(f"/v1/shipments/{awb}/rto", json={}, headers=headers)
    ).status_code == 200
    timeline = (await http.get(f"/v1/shipments/{awb}")).json()["timeline"]
    assert [e["event"] for e in timeline].count("RTO_CONFIRMED") == 1


async def test_rate_limit_resets_each_clock_minute(http):
    codes = [(await http.get("/v1/ndr")).status_code for _ in range(31)]
    assert codes == [200] * 30 + [429]
    assert (await http.get("/v1/ndr")).headers["retry-after"] == "40"
