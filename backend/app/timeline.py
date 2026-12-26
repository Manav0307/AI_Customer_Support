"""The story of one shipment: what was said, understood, agreed and sent, in order.

Events are never changed or deleted; the database refuses it. They point to messages,
proposals and writes instead of copying them, so private text stays in one place.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ChatMessage, Event, Ndr, Proposal, TmsWrite

SENDERS = {
    "customer": ("customer", "Customer wrote"),
    "agent": ("agent", "Agent wrote"),
    "human": ("person", "Team member wrote"),
}
FOUND_BY = {"webhook": "Received by webhook", "poll": "Found by polling"}
HOW_CONFIRMED = {
    "response": "The TMS confirmed it.",
    "found": "The TMS response was lost, but the shipment shows the change.",
    "already_there": "The shipment already had this change, so nothing was sent.",
}


@dataclass
class Entry:
    at: datetime
    actor: str  # customer, agent, person, tms, system
    kind: str
    title: str
    detail: str = ""


def record(session: AsyncSession, ndr_pk: int, kind: str, **data: Any) -> None:
    """Add an event. It is saved together with the change it describes."""
    session.add(Event(ndr_pk=ndr_pk, kind=kind, data=data))


async def read_timeline(session: AsyncSession, tenant_id: int, awb: str) -> list[Entry]:
    """Every failed delivery of one shipment, and all that followed."""
    ndrs = list(
        await session.scalars(
            select(Ndr).where(Ndr.tenant_id == tenant_id, Ndr.awb == awb).order_by(Ndr.attempted_at)
        )
    )
    failures = {
        n.id: Entry(
            n.attempted_at, "tms", "delivery_failed", f"Delivery attempt {n.attempt_no} failed",
            f"{n.reason_code}. {n.courier_remark}".strip(),
        )
        for n in ndrs
    }  # fmt: skip
    found = {
        n.id: Entry(n.first_seen_at, "system", "received", FOUND_BY[n.found_by])
        for n in ndrs
        if n.found_by in FOUND_BY
    }
    rows = await session.scalars(
        select(Event).where(Event.ndr_pk.in_([n.id for n in ndrs])).order_by(Event.id)
    )
    events = list(rows)

    async def load(model: type, name: str) -> dict[int, Any]:
        ids = {e.data[name] for e in events if e.data.get(name)}
        if not ids:
            return {}
        found = await session.scalars(select(model).where(model.id.in_(ids)))
        return {row.id: row for row in found}

    messages = await load(ChatMessage, "message_id")
    proposals = await load(Proposal, "proposal_id")
    writes = await load(TmsWrite, "write_id")
    # Our clock and the TMS clock differ, so order by failed delivery, not only by time.
    steps = {
        ndr_id: [failure, *([found[ndr_id]] if ndr_id in found else [])]
        for ndr_id, failure in failures.items()
    }
    for event in events:
        data = event.data
        actor, title, detail = _describe(
            event.kind,
            data,
            messages.get(data.get("message_id")),
            proposals.get(data.get("proposal_id")),
            writes.get(data.get("write_id")),
        )
        steps[event.ndr_pk].append(Entry(event.at, actor, event.kind, title, detail))
    return [entry for entries in steps.values() for entry in entries]


def describe_action(action: str, payload: dict[str, Any]) -> str:
    match action:
        case "reattempt":
            return f"Deliver on {payload.get('date')}, {payload.get('slot')}"
        case "address":
            parts = (payload.get(k) for k in ("line1", "landmark", "city", "pincode"))
            return "Change address to " + ", ".join(p for p in parts if p)
        case "payment-mode":
            return "Switch to online payment"
        case "rto":
            return "Return the parcel"
        case "opt-out":
            return "Stop messages to this customer"
    return action


def _describe(
    kind: str,
    data: dict[str, Any],
    message: ChatMessage | None,
    proposal: Proposal | None,
    write: TmsWrite | None,
) -> tuple[str, str, str]:
    """Who did it, a title and the details, in plain English."""
    agreed = "; ".join(describe_action(a["action"], a["payload"]) for a in proposal.actions) if (
        proposal
    ) else ""  # fmt: skip
    wanted = describe_action(write.action, write.payload) if write else ""
    said = f"“{message.text}”" if message else ""

    match kind:
        case "started":
            return "agent", "Conversation started", f"Source: {data['source']}"
        case "skipped":
            return "system", "Customer not contacted", f"The shipment is already {data['status']}"
        case "message":
            actor, title = SENDERS[message.sender] if message else ("system", "Message removed")
            if data.get("by"):
                title = f"{data['by']} wrote"
            return actor, title, message.text if message else ""
        case "taken_over":
            detail = f"From {data['previous']}" if data.get("previous") else "The agent is silent"
            return "person", f"{data['by']} took over", detail
        case "handed_back":
            return "person", f"{data['by']} handed the chat back to the agent", ""
        case "finished":
            return "person", f"{data['by']} finished the chat", ""
        case "staff_change":
            return "person", f"{data['by']} made a change", agreed
        case "phone_viewed":
            return "person", f"{data['by']} viewed the phone number", ""
        case "understood":
            reader = "rules" if data["by"] == "rules" else f"AI ({data['by']})"
            found = ", ".join(data["found"]) or "nothing clear"
            return "agent", "Agent understood", f"{found}. Read by {reader}."
        case "pincode_checked":
            result = {
                None: "Covered by delivery",
                "bad_pincode": "Not a valid pincode",
                "unserviceable": "Valid, but not covered by delivery",
                "unavailable": "The TMS did not answer",
            }[data["problem"]]
            return "tms", "Pincode checked", result
        case "proposed":
            return "agent", "Agent asked for a yes", agreed
        case "confirmed":
            return "customer", "Customer agreed", f"{said} to: {agreed}"
        case "write_sent":
            body = json.dumps(write.payload, ensure_ascii=False) if write else ""
            key = write.idempotency_key[:8] if write else ""
            detail = f"{write.action if write else ''} {body}, key {key}…"
            return "system", f"Sent to the TMS (try {data['attempt']})", detail
        case "write_succeeded":
            detail = f"{wanted}. {HOW_CONFIRMED[data['how']]}{_problems(data)}"
            return "tms", "Saved in the TMS", detail
        case "write_rejected":
            detail = f"{wanted}. Reason: {data['code']}."
            if data.get("status"):
                slot = data.get("next_attempt")
                booked = f" for {slot['date']}, {slot['slot']}" if slot else ""
                detail += f" Someone else had already set the shipment to {data['status']}{booked}."
            return "tms", "Not saved in the TMS", detail + _problems(data)
        case "write_waiting":
            detail = f"{wanted}. Next try in {data['retry_in']} seconds.{_problems(data)}"
            return "system", "TMS result not known yet", detail
        case "reminded":
            return "system", "No reply, so a reminder is due", ""
        case "handed_over":
            return "agent", "Passed to a person", data["reason"].replace("_", " ")
        case "opted_out":
            return "customer", "Customer opted out", "No more messages will be sent"
        case "closed":
            return "agent", "Conversation closed politely", ""
        case "resolved":
            return "agent", "Resolved", data["outcome"].replace("_", " ")
    return "system", kind.replace("_", " ").capitalize(), ""


def _problems(data: dict[str, Any]) -> str:
    problems = data.get("problems")
    return f" Problems on the way: {', '.join(problems)}." if problems else ""
