"""Brings failed deliveries from the TMS into our database, each exactly once."""

import asyncio
import logging
import time
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Ndr
from app.tms.client import TmsClient

log = logging.getLogger(__name__)
Sessions = async_sessionmaker[AsyncSession]

POLL_SECONDS = 60
BACKUP_POLL_SECONDS = 300  # once the TMS has our webhook address
FULL_LOAD_SECONDS = 3600
FULL_LOAD_PAUSE = 4  # between pages, so webhooks and outreach do not wait behind it


def _to_row(tenant_id: int, event: dict[str, Any]) -> dict[str, Any]:
    customer = event["customer"]
    return {
        "tenant_id": tenant_id,
        "ndr_id": event["ndr_id"],
        "awb": event["awb"],
        "brand": event["brand"],
        "reason_code": event["reason_code"],
        "courier_remark": event.get("courier_remark") or "",
        "attempt_no": event["attempt_no"],
        "attempted_at": datetime.fromisoformat(event["attempted_at"]),
        "payment_mode": event["payment_mode"],
        "cod_amount": event["cod_amount"],
        "customer_name": customer["name"],
        "customer_phone": customer["phone"],
        "preferred_language": customer.get("preferred_language"),
        "address": event["address"],
        "items": event["items"],
    }


async def save_ndrs(
    sessions: Sessions, tenant_id: int, events: Iterable[dict[str, Any]], *, found_by: str = "poll"
) -> int:
    """Store events we have not seen. Returns how many were new."""
    rows = []
    for event in events:
        try:
            rows.append({**_to_row(tenant_id, event), "found_by": found_by})
        except (KeyError, TypeError, ValueError) as exc:
            # One bad event must not block the rest of its page.
            name = event.get("ndr_id") if isinstance(event, dict) else None
            log.error("Skipped unreadable NDR %s: %s", name, type(exc).__name__)
    if not rows:
        return 0
    async with sessions.begin() as session:
        result = await session.scalars(
            insert(Ndr)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["tenant_id", "ndr_id"])
            .returning(Ndr.id)
        )
        return len(result.all())


async def load_all(
    sessions: Sessions, client: TmsClient, tenant_id: int, *, pause: float = 0
) -> int:
    """Read every page. Pages can shift while we read; the next run fills any gap."""
    new, page = 0, 1
    while page:
        body = await client.list_ndrs(page)
        new += await save_ndrs(sessions, tenant_id, body["data"])
        page = body["next_page"]
        await asyncio.sleep(pause)
    log.info("Full load finished: %d new NDRs", new)
    return new


async def load_newest(sessions: Sessions, client: TmsClient, tenant_id: int, page_hint: int) -> int:
    """Read backwards from the last page, where the TMS adds new events.

    Returns the last page number, to use as the next hint.
    """
    body = await client.list_ndrs(max(page_hint, 1))
    last_page = max(-(-body["total"] // body["per_page"]), 1)
    if body["page"] != last_page:
        body = await client.list_ndrs(last_page)

    page = last_page
    while await save_ndrs(sessions, tenant_id, body["data"]) and page > 1:
        page -= 1
        body = await client.list_ndrs(page)
    return last_page


async def load_one(sessions: Sessions, client: TmsClient, tenant_id: int, awb: str) -> bool:
    """Fetch one shipment after a webhook, which itself is not trusted. False if unknown."""
    events = await client.find_ndrs(awb, urgent=False)
    await save_ndrs(sessions, tenant_id, events)
    return bool(events)


class Poller:
    """The backup for webhooks: the newest page often, everything at the start and hourly."""

    def __init__(self, sessions: Sessions, client: TmsClient, tenant_id: int) -> None:
        self._sessions = sessions
        self._client = client
        self._tenant_id = tenant_id
        self._last_page = 1
        self._next_full_load = 0.0
        self._lock = asyncio.Lock()
        self.seconds: float = POLL_SECONDS

    async def run_once(self) -> None:
        if time.monotonic() >= self._next_full_load:
            async with self._sessions() as session:
                known = await session.scalar(
                    select(Ndr.id).where(Ndr.tenant_id == self._tenant_id).limit(1)
                )
            pause = FULL_LOAD_PAUSE if known else 0
            await load_all(self._sessions, self._client, self._tenant_id, pause=pause)
            self._next_full_load = time.monotonic() + FULL_LOAD_SECONDS
        await self.newest()

    async def newest(self) -> None:
        async with self._lock:
            self._last_page = await load_newest(
                self._sessions, self._client, self._tenant_id, self._last_page
            )
