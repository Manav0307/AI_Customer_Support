"""Background work: new failed deliveries, unfinished TMS writes, reminders."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.agent.service import Agent
from app.config import get_settings
from app.tms.client import TmsClient, TmsError
from app.tms.ingest import BACKUP_POLL_SECONDS, Poller, Sessions
from app.tms.registry import TmsRegistry
from app.tms.writes import due_writes, send_write
from app.webhooks import Inbox, register

log = logging.getLogger(__name__)

WRITE_SECONDS = 5
NUDGE_SECONDS = 15
INBOX_SECONDS = 5  # for retries; a new event wakes the worker at once
LOCK_ID = 727001  # any fixed number; marks "this process runs the worker"


async def run_worker(
    engine: AsyncEngine,
    sessions: Sessions,
    registry: TmsRegistry,
    poll: TmsClient | None,
    tenant: int,
    agent: Agent | None = None,
    inbox: Inbox | None = None,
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
                            tasks.create_task(_every(lambda p=poller: p.seconds, poller.run_once))
                            if inbox:
                                tasks.create_task(_read_inbox(inbox, poll, poller, tenant))
                            if public_url := get_settings().public_url:
                                tasks.create_task(
                                    _keep_registered(sessions, poll, poller, tenant, public_url)
                                )
        except Exception:
            log.exception("Worker stopped; starting again")
        await asyncio.sleep(10)


async def _check_lock(lock) -> None:
    """If the database connection drops, so does the lock. This error restarts the worker."""
    while True:
        await asyncio.sleep(15)
        await lock.execute(text("SELECT 1"))


async def _every(seconds: float | Callable[[], float], job: Callable[[], Awaitable[None]]) -> None:
    while True:
        try:
            await job()
        except Exception:
            log.exception("Background job failed; it will run again")
        await asyncio.sleep(seconds() if callable(seconds) else seconds)


async def _read_inbox(inbox: Inbox, client: TmsClient, poller: Poller, tenant: int) -> None:
    while True:
        try:
            await inbox.process(client, poller, tenant)
        except Exception:
            log.exception("Could not process webhook events; trying again")
        await inbox.wait(INBOX_SECONDS)


async def _keep_registered(
    sessions: Sessions, client: TmsClient, poller: Poller, tenant: int, public_url: str
) -> None:
    """Polling slows down only after the TMS has accepted our address."""
    wait = 30
    while True:
        try:
            await register(sessions, client, tenant, public_url)
            poller.seconds = BACKUP_POLL_SECONDS
            return
        except TmsError as exc:
            log.warning("Could not register the webhook, next try in %d s: %s", wait, exc)
        await asyncio.sleep(wait)
        wait = min(wait * 2, 600)


async def resume_writes(sessions: Sessions, registry: TmsRegistry) -> None:
    ids = await due_writes(sessions)
    await asyncio.gather(*(send_write(sessions, registry, i) for i in ids))
