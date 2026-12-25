"""Background work: poll for new NDRs and finish incomplete TMS writes."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.agent.service import Agent
from app.config import get_settings
from app.tms.client import TmsClient
from app.tms.ingest import Sessions, load_all, load_newest
from app.tms.registry import TmsRegistry
from app.tms.writes import due_writes, send_write

log = logging.getLogger(__name__)

POLL_SECONDS = 60
FULL_LOAD_SECONDS = 3600
WRITE_SECONDS = 5
NUDGE_SECONDS = 15
LOCK_ID = 727001  # any fixed number; marks "this process runs the worker"


async def run_worker(
    engine: AsyncEngine,
    sessions: Sessions,
    registry: TmsRegistry,
    poll: TmsClient | None,
    tenant: int,
    agent: Agent | None = None,
) -> None:
    """Run until cancelled. During a deployment two copies exist; only one works."""
    while True:
        try:
            async with engine.connect() as lock:
                lock = await lock.execution_options(isolation_level="AUTOCOMMIT")
                if await lock.scalar(text("SELECT pg_try_advisory_lock(:id)"), {"id": LOCK_ID}):
                    log.info("Worker started")
                    async with asyncio.TaskGroup() as tasks:
                        tasks.create_task(_check_lock(lock))
                        tasks.create_task(
                            _every(WRITE_SECONDS, lambda: resume_writes(sessions, registry))
                        )
                        if agent:
                            tasks.create_task(_every(WRITE_SECONDS, agent.finish_waiting_proposals))
                            tasks.create_task(_every(NUDGE_SECONDS, agent.nudge_silent))
                            if poll and get_settings().outreach_enabled:
                                tasks.create_task(
                                    _every(WRITE_SECONDS, lambda: agent.start_outreach(tenant))
                                )
                        if poll:
                            poller = Poller(sessions, poll, tenant)
                            tasks.create_task(_every(POLL_SECONDS, poller.run_once))
        except Exception:
            log.exception("Worker stopped; starting again")
        await asyncio.sleep(10)


async def _check_lock(lock) -> None:
    """If the database connection drops, so does the lock. This error restarts the worker."""
    while True:
        await asyncio.sleep(15)
        await lock.execute(text("SELECT 1"))


async def _every(seconds: float, job: Callable[[], Awaitable[None]]) -> None:
    while True:
        try:
            await job()
        except Exception:
            log.exception("Background job failed; it will run again")
        await asyncio.sleep(seconds)


async def resume_writes(sessions: Sessions, registry: TmsRegistry) -> None:
    ids = await due_writes(sessions)
    await asyncio.gather(*(send_write(sessions, registry, i) for i in ids))


class Poller:
    """Full load at the start and every hour; otherwise only the newest page."""

    def __init__(self, sessions: Sessions, client: TmsClient, tenant_id: int) -> None:
        self._sessions = sessions
        self._client = client
        self._tenant_id = tenant_id
        self._last_page = 1
        self._next_full_load = 0.0

    async def run_once(self) -> None:
        if time.monotonic() >= self._next_full_load:
            await load_all(self._sessions, self._client, self._tenant_id)
            self._next_full_load = time.monotonic() + FULL_LOAD_SECONDS
        self._last_page = await load_newest(
            self._sessions, self._client, self._tenant_id, self._last_page
        )
