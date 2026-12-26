"""TMS webhooks: the main way we hear about a failed delivery.

An event is saved before we answer, so a restart loses nothing. It is only a signal:
we always read the real shipment from the TMS. Polling finds what the TMS drops.
"""

import asyncio
import json
import logging
import re
from collections.abc import Iterable
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.models import Ndr, Tenant, WebhookEvent
from app.security import fingerprint, is_webhook_token, webhook_token
from app.tms.client import TmsClient, TmsError
from app.tms.ingest import Poller, Sessions, load_one

log = logging.getLogger(__name__)
router = APIRouter()

MAX_BODY = 256 * 1024
MAX_SHIPMENTS = 200  # in one call
AWB = re.compile(r"[A-Za-z0-9]{4,40}")
AWB_NAMES = {"awb", "awbno", "awbnumber", "waybill", "waybillnumber"}
UNKNOWN = ""  # an event in which we found no shipment number

BATCH = 50
ONE_BY_ONE = 3  # with more events than this, one poll is cheaper than a call for each
MAX_ATTEMPTS = 8


def find_awbs(value: Any) -> set[str]:
    """The TMS does not document its webhook format, so look at every level."""
    found: set[str] = set()
    waiting = [value]
    while waiting and len(found) < MAX_SHIPMENTS:
        item = waiting.pop()
        if isinstance(item, list):
            waiting.extend(item)
        elif isinstance(item, dict):
            for name, inner in item.items():
                if re.sub(r"[^a-z]", "", name.lower()) in AWB_NAMES:
                    if isinstance(inner, str) and AWB.fullmatch(inner):
                        found.add(inner)
                waiting.append(inner)
    return found


def field_names(value: Any) -> list[str]:
    """What an event looks like, without any of its values, so it is safe to log."""
    names: set[str] = set()
    waiting = [value]
    while waiting and len(names) < 40:
        item = waiting.pop()
        if isinstance(item, list):
            waiting.extend(item)
        elif isinstance(item, dict):
            names.update(n for n in item if re.fullmatch(r"[A-Za-z_\-]{1,40}", n))
            waiting.extend(item.values())
    return sorted(names)


class Inbox:
    """Saved webhook events, and the work of turning them into failed deliveries."""

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions
        self._arrived = asyncio.Event()
        self._format_logged = False

    async def receive(self, body: Any) -> None:
        awbs = find_awbs(body)
        if not awbs or not self._format_logged:
            log.info("Webhook with %d shipments, fields: %s", len(awbs), field_names(body))
            self._format_logged = True
        await self.save(awbs or {UNKNOWN})

    async def save(self, awbs: Iterable[str]) -> None:
        """Repeated events join the one that is still waiting."""
        event = insert(WebhookEvent).values(
            [{"awb": awb, "status": "waiting", "signals": 1, "attempts": 0} for awb in sorted(awbs)]
        )
        async with self._sessions.begin() as session:
            await session.execute(
                event.on_conflict_do_update(
                    index_elements=["awb"],
                    index_where=text("status = 'waiting'"),
                    set_={"signals": WebhookEvent.signals + 1, "next_attempt_at": func.now()},
                )
            )
        self._arrived.set()

    async def wait(self, seconds: float) -> None:
        """Until an event arrives, or this much time has passed."""
        try:
            async with asyncio.timeout(seconds):
                await self._arrived.wait()
        except TimeoutError:
            pass
        self._arrived.clear()

    async def process(self, client: TmsClient, poller: Poller, tenant_id: int) -> None:
        async with self._sessions() as session:
            found = await session.scalars(
                select(WebhookEvent)
                .where(WebhookEvent.status == "waiting", WebhookEvent.next_attempt_at <= func.now())
                .order_by(WebhookEvent.id)
                .limit(BATCH)
            )
            events = list(found)
        polled = len(events) > ONE_BY_ONE or any(e.awb == UNKNOWN for e in events)
        if polled:
            try:
                await poller.newest()
            except TmsError:
                for event in events:
                    await self._retry(event)
                return
        for event in events:
            known = event.awb == UNKNOWN or (polled and await self._is_saved(event, tenant_id))
            if not known:
                try:
                    known = await load_one(self._sessions, client, tenant_id, event.awb)
                except TmsError:
                    known = False
            if known:
                await self._finish(event, tenant_id)
            else:  # the TMS failed, or its list does not show this shipment yet
                await self._retry(event)

    async def _is_saved(self, event: WebhookEvent, tenant_id: int) -> bool:
        async with self._sessions() as session:
            found = await session.scalar(
                select(Ndr.id)
                .where(
                    Ndr.tenant_id == tenant_id,
                    Ndr.awb == event.awb,
                    Ndr.first_seen_at >= event.received_at,
                )
                .limit(1)
            )
        return found is not None

    async def _finish(self, event: WebhookEvent, tenant_id: int) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(Ndr)
                .where(
                    Ndr.tenant_id == tenant_id,
                    Ndr.awb == event.awb,
                    Ndr.found_by == "poll",
                    Ndr.first_seen_at >= event.received_at,
                )
                .values(found_by="webhook")
            )
            # Another signal during our work may mean another failure, so look once more.
            await session.execute(
                update(WebhookEvent)
                .where(WebhookEvent.id == event.id, WebhookEvent.signals == event.signals)
                .values(status="done", processed_at=func.now())
            )

    async def _retry(self, event: WebhookEvent) -> None:
        attempts = event.attempts + 1
        values: dict[str, Any] = {"attempts": attempts}
        if attempts >= MAX_ATTEMPTS:
            log.warning("Gave up on the webhook event for %s; polling will find it", event.awb)
            values |= {"status": "gave_up", "processed_at": func.now()}
        else:
            wait = timedelta(seconds=min(5 * 2**attempts, 600))
            values["next_attempt_at"] = func.now() + wait
        async with self._sessions.begin() as session:
            await session.execute(
                update(WebhookEvent).where(WebhookEvent.id == event.id).values(values)
            )


async def register(sessions: Sessions, client: TmsClient, tenant_id: int, public_url: str) -> None:
    """Give the TMS our address, once for each address."""
    url = f"{public_url.rstrip('/')}/api/webhooks/tms/{webhook_token()}"
    mark = fingerprint(url)
    async with sessions() as session:
        if (await session.get_one(Tenant, tenant_id)).webhook_mark == mark:
            return
    answer = await client.register_webhook(url)
    async with sessions.begin() as session:
        await session.execute(
            update(Tenant)
            .where(Tenant.id == tenant_id)
            .values(webhook_mark=mark, webhook_registered_at=func.now())
        )
    log.info("Webhook registered. The TMS answered with fields: %s", field_names(answer))


@router.post("/api/webhooks/tms/{token}", status_code=202)
async def receive(token: str, request: Request) -> dict[str, bool]:
    if not is_webhook_token(token) or request.app.state.poll_client is None:
        raise HTTPException(404)
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413)
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        body = None  # still a signal: only the TMS knows this address
    await request.app.state.inbox.receive(body)
    return {"accepted": True}
