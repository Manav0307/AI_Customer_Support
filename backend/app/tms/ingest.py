"""Brings failed deliveries from the TMS into our database, each exactly once."""

import logging
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Ndr
from app.tms.client import TmsClient

log = logging.getLogger(__name__)
Sessions = async_sessionmaker[AsyncSession]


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


async def save_ndrs(sessions: Sessions, tenant_id: int, events: Iterable[dict[str, Any]]) -> int:
    """Store events we have not seen. Returns how many were new."""
    rows = []
    for event in events:
        try:
            rows.append(_to_row(tenant_id, event))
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


async def load_all(sessions: Sessions, client: TmsClient, tenant_id: int) -> int:
    """Read every page. Pages can shift while we read; the next run fills any gap."""
    new, page = 0, 1
    while page:
        body = await client.list_ndrs(page)
        new += await save_ndrs(sessions, tenant_id, body["data"])
        page = body["next_page"]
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


async def load_one(sessions: Sessions, client: TmsClient, tenant_id: int, awb: str) -> int:
    """Fetch one shipment's NDR after a webhook. The webhook itself is not trusted."""
    return await save_ndrs(sessions, tenant_id, await client.find_ndrs(awb, urgent=False))
