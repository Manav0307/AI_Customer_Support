import os
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://ndr:ndr@127.0.0.1:5440/ndr_test"
)
# The tests empty every table, so never let them near another database.
assert TEST_DATABASE_URL.endswith("_test"), "TEST_DATABASE_URL must end with _test"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

import asyncio  # noqa: E402

import asyncpg  # noqa: E402
import httpx  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.db import Base  # noqa: E402
from app.models import Tenant  # noqa: E402
from app.tms.client import TmsClient  # noqa: E402
from app.tms.limiter import RateLimiter  # noqa: E402
from app.tms.registry import TmsRegistry, get_or_create_tenant  # noqa: E402
from fake_tms.server import create_app  # noqa: E402


async def no_sleep(_: float) -> None:
    await asyncio.sleep(0)


class SkippedTime:
    """A clock for the limiter that jumps forward instead of waiting."""

    now = 0.0

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


@pytest.fixture(scope="session")
def database() -> str:
    """Create the test database once and build it with the real migrations."""

    async def create() -> None:
        server, name = TEST_DATABASE_URL.replace("+asyncpg", "").rsplit("/", 1)
        conn = await asyncpg.connect(f"{server}/postgres")
        try:
            if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
                await conn.execute(f'CREATE DATABASE "{name}"')
        finally:
            await conn.close()

    asyncio.run(create())
    command.upgrade(Config("alembic.ini"), "head")
    return TEST_DATABASE_URL


@pytest.fixture
async def engine(database: str):
    engine = create_async_engine(database, poolclass=NullPool)
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield engine
    await engine.dispose()


@pytest.fixture
def sessions(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


@dataclass
class World:
    """A fake TMS, one tenant on it, and our client connected to both."""

    app: FastAPI
    http: httpx.AsyncClient
    tenant: Tenant
    registry: TmsRegistry
    client: TmsClient

    async def fault(self, kind: str, **options) -> None:
        body = {"kind": kind, "seconds": 5, **options}
        (await self.http.post("/_fake/faults", json=body)).raise_for_status()

    async def clear_faults(self) -> None:
        await self.http.delete("/_fake/faults")

    @property
    def tms(self):
        """The tenant's real state inside the fake, without going through the API."""
        return next(iter(self.app.state.tenants.values()))

    def events(self, awb: str, name: str) -> int:
        return [e["event"] for e in self.tms.shipments[awb]["timeline"]].count(name)


@pytest.fixture
async def make_world(sessions) -> AsyncIterator[Callable]:
    opened: list[httpx.AsyncClient] = []

    async def make(**options) -> World:
        app = create_app(**{"seed_count": 3, "rate_limit": 100_000, **options})
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://tms")
        opened.append(http)
        key = (await http.post("/v1/sandbox/tenants", json={})).json()["api_key"]
        async with sessions.begin() as session:
            tenant = await get_or_create_tenant(session, key)
        time = SkippedTime()
        limiter = RateLimiter(100_000, reserved=0, clock=time.clock, sleep=time.sleep)
        client = TmsClient(http, key, limiter, timeout=0.2, sleep=no_sleep)
        registry = TmsRegistry(http)
        registry._clients[tenant.id] = client
        return World(app, http, tenant, registry, client)

    yield make
    for http in opened:
        await http.aclose()


@pytest.fixture
async def world(make_world) -> World:
    return await make_world()
