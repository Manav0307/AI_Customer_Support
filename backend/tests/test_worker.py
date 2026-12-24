import asyncio
import contextlib

from sqlalchemy import func, select

from app.models import Ndr, Tenant
from app.security import decrypt, encrypt
from app.worker import run_worker


async def test_only_one_of_two_workers_polls(engine, sessions, make_world):
    world = await make_world(seed_count=120)
    calls = 0
    original = world.client.list_ndrs

    async def counted(page):
        nonlocal calls
        calls += 1
        return await original(page)

    world.client.list_ndrs = counted
    args = (engine, sessions, world.registry, world.client, world.tenant.id)
    workers = [asyncio.create_task(run_worker(*args)) for _ in range(2)]
    try:
        async with asyncio.timeout(10):
            while calls < 5:  # 3 pages in the full load, then 2 for the newest
                await asyncio.sleep(0.05)
        await asyncio.sleep(0.5)
    finally:
        for worker in workers:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker
    assert calls == 5
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Ndr)) == 120


async def test_tms_keys_are_encrypted_in_the_database(world, sessions):
    key = next(iter(world.app.state.tenants))
    async with sessions() as session:
        tenant = await session.get_one(Tenant, world.tenant.id)
    assert key not in tenant.api_key_encrypted + tenant.key_fingerprint
    assert decrypt(tenant.api_key_encrypted) == key
    assert encrypt(key) != encrypt(key)
