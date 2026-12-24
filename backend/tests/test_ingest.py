import httpx
import pytest
from sqlalchemy import func, select

from app.models import Ndr
from app.tms.ingest import load_all, load_newest, load_one, save_ndrs


async def count(sessions) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(Ndr))


async def create_ndr(world, name="New Customer") -> str:
    key = next(iter(world.app.state.tenants))
    r = await world.http.post(
        "/v1/sandbox/ndr",
        json={"reason_code": "ADDRESS_ISSUE", "language": "ta", "customer_name": name},
        headers={"Authorization": f"Bearer {key}"},
    )
    return r.json()["awb"]


async def test_all_2000_events_load_once_from_a_flaky_tms(make_world, sessions):
    world = await make_world(seed_count=2000, error_rate=0.05)
    assert await load_all(sessions, world.client, world.tenant.id) == 2000
    assert await load_all(sessions, world.client, world.tenant.id) == 0
    assert await count(sessions) == 2000


async def test_newest_events_need_only_a_few_calls(make_world, sessions):
    world = await make_world(seed_count=500)
    await load_all(sessions, world.client, world.tenant.id)
    hint = await load_newest(sessions, world.client, world.tenant.id, 1)

    awb = await create_ndr(world)  # lands on a new page, 11
    before = world.tms.calls_in_window
    assert await load_newest(sessions, world.client, world.tenant.id, hint) == 11
    assert world.tms.calls_in_window - before <= 3
    async with sessions() as session:
        saved = await session.scalar(select(Ndr).where(Ndr.awb == awb))
    assert (saved.customer_name, saved.preferred_language) == ("New Customer", "ta")


async def test_newest_events_can_span_several_pages(make_world, sessions):
    world = await make_world(seed_count=60)
    await load_all(sessions, world.client, world.tenant.id)
    for i in range(130):
        await create_ndr(world, f"Customer {i}")
    await load_newest(sessions, world.client, world.tenant.id, 2)
    assert await count(sessions) == 190


async def test_a_later_load_fills_gaps_left_by_shifting_pages(make_world, sessions):
    world = await make_world(seed_count=120)

    class ShiftingClient:
        """Closes three shipments after page 1, so three others slip past us."""

        async def list_ndrs(self, page):
            body = await world.client.list_ndrs(page)
            if page == 1:
                for ndr in world.tms.ndrs[:3]:
                    world.tms.shipments[ndr["awb"]]["status"] = "RTO_CONFIRMED"
            return body

    assert await load_all(sessions, ShiftingClient(), world.tenant.id) == 117
    assert await load_all(sessions, world.client, world.tenant.id) == 3


async def test_webhook_and_polling_do_not_duplicate(world, sessions):
    awb = await create_ndr(world)
    assert await load_one(sessions, world.client, world.tenant.id, awb) == 1
    assert await load_one(sessions, world.client, world.tenant.id, awb) == 0
    await load_all(sessions, world.client, world.tenant.id)
    assert await count(sessions) == 4


async def test_one_unreadable_event_does_not_block_the_rest(world, sessions):
    good, other = world.tms.ndrs[:2]
    broken = {**other, "customer": None}
    assert await save_ndrs(sessions, world.tenant.id, [good, broken, "nonsense"]) == 1


async def test_tenants_are_kept_apart(make_world, sessions):
    one, two = await make_world(), await make_world()
    event = one.tms.ndrs[0]
    assert await save_ndrs(sessions, one.tenant.id, [event]) == 1
    assert await save_ndrs(sessions, two.tenant.id, [event]) == 1


@pytest.fixture
async def api(world, sessions):
    from app import main

    state = main.app.state
    state.sessions, state.registry = sessions, world.registry
    state.poll_client, state.poll_tenant_id = world.client, world.tenant.id
    transport = httpx.ASGITransport(main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://app") as client:
        yield client


@pytest.mark.parametrize("shape", [lambda a: {"awb": a}, lambda a: {"data": [{"ndr": {"awb": a}}]}])
async def test_webhook_fetches_the_real_ndr(api, world, sessions, shape):
    from app.security import webhook_token

    awb = await create_ndr(world)
    forged = {**shape(awb), "customer": {"name": "Forged"}}
    r = await api.post(f"/api/webhooks/tms/{webhook_token()}", json=forged)
    assert (r.status_code, r.json()) == (202, {"accepted": True})
    async with sessions() as session:
        saved = await session.scalar(select(Ndr).where(Ndr.awb == awb))
    assert saved.customer_name == "New Customer"


async def test_webhook_rejects_strangers_and_nonsense(api, sessions):
    from app.security import webhook_token

    assert (await api.post("/api/webhooks/tms/wrong", json={"awb": "DLV1"})).status_code == 404
    url = f"/api/webhooks/tms/{webhook_token()}"
    assert (await api.post(url, content="not json")).status_code == 400
    assert (await api.post(url, json={"awb": "../../x"})).json() == {"accepted": False}
    assert await count(sessions) == 0
