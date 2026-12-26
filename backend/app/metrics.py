"""The numbers in the console. Every number is about deliveries that failed in one period."""

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# One row per failed delivery. "Rescued" means a fix is saved in the TMS and the parcel is
# not going back; it does not mean delivered.
_COHORT = """
WITH fixes AS (
    SELECT ndr_pk,
           bool_or(action = 'rto' AND status = 'succeeded') AS returned,
           min(completed_at) AS first_saved
    FROM tms_writes
    WHERE status IN ('succeeded', 'replaced') AND action <> 'opt-out'
    GROUP BY ndr_pk
), first_messages AS (
    SELECT conversation_id, min(created_at) AS sent_at
    FROM messages WHERE sender <> 'customer' GROUP BY conversation_id
), cohort AS (
    SELECT n.reason_code, n.attempted_at, m.sent_at, c.state,
           f.first_saved, coalesce(f.returned, false) AS returned
    FROM ndrs n
    LEFT JOIN conversations c ON c.ndr_pk = n.id
    LEFT JOIN first_messages m ON m.conversation_id = c.id
    LEFT JOIN fixes f ON f.ndr_pk = n.id
    WHERE (n.tenant_id = :tenant OR c.id IS NOT NULL)
      AND n.attempted_at >= :start AND n.attempted_at < :end
      AND (:brand = '' OR n.brand = :brand)
      AND (:source = '' OR c.source = :source)
)
"""
_COUNTS = """
    count(*) AS failed,
    count(sent_at) AS contacted,
    count(first_saved) FILTER (WHERE sent_at IS NOT NULL) AS resolved,
    count(first_saved) FILTER (WHERE sent_at IS NOT NULL AND NOT returned) AS rescued
"""


@dataclass
class Scope:
    tenant: int
    brand: str = ""
    source: str = ""


async def _totals(
    session: AsyncSession, scope: Scope, start: datetime, end: datetime
) -> dict[str, Any]:
    row = (
        await session.execute(
            text(
                f"""{_COHORT} SELECT {_COUNTS},
                count(*) FILTER (WHERE state = 'opted_out') AS opted_out,
                count(*) FILTER (WHERE sent_at <= attempted_at + interval '30 minutes')
                    AS contacted_in_time,
                percentile_cont(0.5) WITHIN GROUP (
                    ORDER BY greatest(extract(epoch FROM first_saved - attempted_at), 0)
                ) FILTER (WHERE sent_at IS NOT NULL) AS seconds_from_failure,
                percentile_cont(0.5) WITHIN GROUP (
                    ORDER BY greatest(extract(epoch FROM first_saved - sent_at), 0)
                ) FILTER (WHERE sent_at IS NOT NULL) AS seconds_from_contact
                FROM cohort"""
            ),
            {**asdict(scope), "start": start, "end": end},
        )
    ).one()
    return dict(row._mapping)


async def read_metrics(
    session: AsyncSession, scope: Scope, now: datetime, days: int
) -> dict[str, Any]:
    # The TMS clock runs up to a minute ahead of ours, so leave room at the end.
    end = now + timedelta(hours=1)
    start = now - timedelta(days=days)
    values = {**asdict(scope), "start": start, "end": end}
    current = await _totals(session, scope, start, end)
    previous = await _totals(session, scope, start - timedelta(days=days), start)
    by_day = await session.execute(
        text(
            f"""{_COHORT} SELECT (attempted_at AT TIME ZONE 'Asia/Kolkata')::date AS day, {_COUNTS}
            FROM cohort GROUP BY day ORDER BY day"""
        ),
        values,
    )
    by_reason = await session.execute(
        text(
            f"{_COHORT} SELECT reason_code, {_COUNTS} FROM cohort "
            "GROUP BY reason_code ORDER BY contacted DESC, failed DESC"
        ),
        values,
    )
    writes = await session.execute(
        text(
            """SELECT count(*) FILTER (WHERE status = 'pending') AS waiting,
                      count(*) FILTER (WHERE status = 'rejected' AND created_at >= :start)
                          AS refused
               FROM tms_writes"""
        ),
        {"start": start},
    )
    return {
        "days": days,
        "current": current,
        # Comparing with a period without any contacts would only mislead.
        "previous": previous if previous["contacted"] else None,
        "by_day": [dict(r._mapping) for r in by_day],
        "by_reason": [dict(r._mapping) for r in by_reason],
        "tms_changes": dict(writes.one()._mapping),
    }
