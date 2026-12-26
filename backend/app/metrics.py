"""The numbers in the console. Every number is about deliveries that failed in one period."""

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app import costs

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
    SELECT n.id AS ndr_pk, c.id AS conversation_id, n.reason_code, n.attempted_at,
           m.sent_at, c.state,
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
                count(*) FILTER (WHERE sent_at IS NOT NULL AND first_saved IS NULL
                    AND state NOT IN ('closed', 'opted_out')) AS pending,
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


async def _cost(session: AsyncSession, values: dict[str, Any], rescued: int) -> dict[str, Any]:
    """All chats of the period, successful or not, divided by the rescued shipments."""
    counted = (
        await session.execute(
            text(
                f"""{_COHORT} SELECT
                (SELECT count(*) FROM messages m JOIN cohort USING (conversation_id)
                    WHERE m.sender <> 'customer') AS messages,
                (SELECT count(DISTINCT e.ndr_pk) FROM events e JOIN cohort USING (ndr_pk)
                    WHERE e.kind = 'handed_over') AS handovers"""
            ),
            values,
        )
    ).one()
    calls = await session.execute(
        text(
            f"""{_COHORT} SELECT a.model, sum(a.input_tokens), sum(a.output_tokens)
            FROM ai_calls a JOIN cohort USING (conversation_id) GROUP BY a.model"""
        ),
        values,
    )
    messages = counted.messages * costs.MESSAGE
    ai = sum(costs.ai_cost(model, int(read), int(written)) for model, read, written in calls)
    desk = counted.handovers * costs.HANDOVER
    return {
        "messages": messages,
        "ai": ai,
        "desk": desk,
        "per_rescue": (messages + ai) / rescued if rescued else None,
        "per_rescue_with_desk": (messages + ai + desk) / rescued if rescued else None,
        "hosting_a_month": costs.HOSTING_A_MONTH,
    }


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
    trend = await session.execute(
        text(
            f"""{_COHORT} SELECT to_char(
                    date_trunc(:unit, attempted_at AT TIME ZONE 'Asia/Kolkata'), 'YYYY-MM-DD HH24'
                ) AS at, {_COUNTS},
                percentile_cont(0.5) WITHIN GROUP (
                    ORDER BY greatest(extract(epoch FROM first_saved - attempted_at), 0)
                ) FILTER (WHERE sent_at IS NOT NULL) AS seconds
            FROM cohort GROUP BY 1 ORDER BY 1"""
        ),
        {**values, "unit": "hour" if days == 1 else "day"},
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
        # In Indian time: one step per hour for a single day, otherwise one per day.
        "trend": [dict(r._mapping) for r in trend],
        "by_reason": [dict(r._mapping) for r in by_reason],
        "cost": await _cost(session, values, current["rescued"]),
        "tms_changes": dict(writes.one()._mapping),
    }
