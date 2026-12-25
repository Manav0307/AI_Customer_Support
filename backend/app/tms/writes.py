"""Safe TMS writes: save the intent, send it with a fixed key, and never book twice."""

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.models import Ndr, TmsWrite
from app.tms.client import TmsClient, TmsError, TmsRejected, TmsUnavailable
from app.tms.ingest import Sessions
from app.tms.registry import TmsRegistry

log = logging.getLogger(__name__)

# Longer than a send normally takes. If it does expire early, the fixed key and the
# "finished writes never change" rule still prevent a double booking.
LEASE = timedelta(minutes=5)
MAX_RETRY_DELAY = 300


class ConflictingWrite(Exception):
    """This NDR already has a different write of the same kind."""

    def __init__(self, existing: TmsWrite) -> None:
        super().__init__(f"{existing.action} already exists for this NDR")
        # Plain values, because the row is unreadable once its transaction ends.
        self.write_id = existing.id
        self.payload = existing.payload
        self.status = existing.status


async def plan_write(
    session: AsyncSession, ndr: Ndr, action: str, payload: dict[str, Any], *, request_id: str
) -> TmsWrite:
    """Save the intent. The caller commits it together with its own changes.

    Asking again with the same request_id returns the same write.
    """
    await session.execute(
        insert(TmsWrite)
        .values(
            ndr_pk=ndr.id,
            action=action,
            payload=payload,
            request_id=request_id,
            idempotency_key=str(uuid.uuid4()),
            status="pending",
            attempts=0,
        )
        .on_conflict_do_nothing()
    )
    same = await session.scalar(select(TmsWrite).where(TmsWrite.request_id == request_id))
    if same:
        return same
    existing = await session.scalar(
        select(TmsWrite).where(
            TmsWrite.ndr_pk == ndr.id, TmsWrite.action == action, TmsWrite.status != "rejected"
        )
    )
    if existing is None:
        raise RuntimeError("The write was neither saved nor blocked by another one")
    if existing.payload == payload:
        return existing
    raise ConflictingWrite(existing)


async def send_write(sessions: Sessions, registry: TmsRegistry, write_id: int) -> TmsWrite:
    """Try to complete one saved write, and return its latest state.

    `pending` means we do not know yet; the worker will keep trying.
    """
    write = await _claim(sessions, write_id)
    if write is None:  # finished, or another task is sending it now
        async with sessions() as session:
            return await session.get_one(TmsWrite, write_id)

    client = registry.client_for(write.ndr.tenant)
    awb = write.ndr.awb
    try:
        response = await client.write(
            awb, write.action, write.payload, idempotency_key=write.idempotency_key
        )
    except TmsRejected as exc:
        log.warning("TMS rejected %s for %s: %s", write.action, awb, exc.code)
        return await _finish(sessions, write_id, status="rejected", error_code=exc.code)
    except TmsUnavailable:
        response = await _find_applied(client, write)
        if response is None:
            return await _retry_later(sessions, write)
    return await _finish(sessions, write_id, status="succeeded", response=response)


async def due_writes(sessions: Sessions, limit: int = 20) -> list[int]:
    """Writes to resume: retries that are due and any left behind by a crash."""
    async with sessions() as session:
        ids = await session.scalars(
            select(TmsWrite.id)
            .where(_is_free(), TmsWrite.next_attempt_at <= func.now(), ~_must_wait())
            .order_by(TmsWrite.next_attempt_at)
            .limit(limit)
        )
        return list(ids)


def _is_free():
    return (TmsWrite.status == "pending") & or_(
        TmsWrite.lease_until.is_(None), TmsWrite.lease_until < func.now()
    )


def _must_wait():
    """The TMS refuses every write after an opt-out, so an opt-out goes last."""
    earlier = aliased(TmsWrite)
    return (TmsWrite.action == "opt-out") & exists().where(
        earlier.ndr_pk == TmsWrite.ndr_pk, earlier.status == "pending", earlier.id < TmsWrite.id
    )


async def _claim(sessions: Sessions, write_id: int) -> TmsWrite | None:
    async with sessions.begin() as session:
        claimed = await session.scalar(
            update(TmsWrite)
            .where(TmsWrite.id == write_id, _is_free(), ~_must_wait())
            .values(lease_until=func.now() + LEASE, attempts=TmsWrite.attempts + 1)
            .returning(TmsWrite.id)
        )
        if claimed is None:
            return None
        return await session.get_one(
            TmsWrite,
            write_id,
            options=[selectinload(TmsWrite.ndr).selectinload(Ndr.tenant)],
            populate_existing=True,
        )


async def _finish(sessions: Sessions, write_id: int, **values: Any) -> TmsWrite:
    return await _update(sessions, write_id, completed_at=func.now(), lease_until=None, **values)


async def _retry_later(sessions: Sessions, write: TmsWrite) -> TmsWrite:
    delay = min(5 * 2 ** (write.attempts - 1), MAX_RETRY_DELAY)
    log.warning("%s for %s is still unknown, retrying in %ds", write.action, write.ndr.awb, delay)
    return await _update(
        sessions,
        write.id,
        lease_until=None,
        next_attempt_at=func.now() + timedelta(seconds=delay),
    )


async def _update(sessions: Sessions, write_id: int, **values: Any) -> TmsWrite:
    async with sessions.begin() as session:
        await session.execute(
            # A finished write never changes, even if a slow second sender reports late.
            update(TmsWrite)
            .where(TmsWrite.id == write_id, TmsWrite.status == "pending")
            .values(**values)
        )
        return await session.get_one(TmsWrite, write_id, populate_existing=True)


async def _find_applied(client: TmsClient, write: TmsWrite) -> dict[str, Any] | None:
    """Every response was lost. See whether the shipment already shows the change."""
    try:
        shipment = await client.get_shipment(write.ndr.awb)
    except TmsError:
        return None
    return shipment if is_applied(write.action, write.payload, shipment) else None


def is_applied(action: str, payload: dict[str, Any], shipment: dict[str, Any]) -> bool:
    match action:
        case "reattempt":
            wanted = {"date": payload["date"], "slot": payload["slot"]}
            return (
                shipment.get("status") == "REATTEMPT_SCHEDULED"
                and shipment.get("next_attempt") == wanted
            )
        case "address":
            address = shipment.get("address") or {}
            return all(address.get(k) == v for k, v in payload.items() if v)
        case "payment-mode":
            return str(shipment.get("payment_mode", "")).upper().startswith("PREPAID")
        case "rto":
            return shipment.get("status") == "RTO_CONFIRMED"
        case "opt-out":
            return shipment.get("opted_out") is True
    return False
