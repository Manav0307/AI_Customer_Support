"""The operations console: every failed delivery, its chat, and what the team can do."""

import asyncio
import datetime as dt
import json
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, Select, and_, case, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload

from app.agent import calendar
from app.agent.service import Agent, StaffError
from app.agent.templates import TONES, say
from app.brands import Action, BrandRules, Language, Tone
from app.desk import GUEST, DeskUser, desk_user
from app.guests import hide_case, hide_name, is_private
from app.metrics import Scope, read_metrics
from app.models import (
    BrandSettings,
    ChatMessage,
    Conversation,
    Event,
    Ndr,
    Tenant,
    TmsWrite,
    WebhookEvent,
)
from app.security import chat_token
from app.timeline import read_timeline, record
from app.tms.client import TmsError

router = APIRouter(prefix="/api", dependencies=[Depends(desk_user)])
PAGE = 50
STREAM_SECONDS = 600  # then the browser reconnects, which checks the login again

# What the team sees, from our internal conversation states
GROUPS = {
    "needs_human": ("needs_human",),
    "with_team": ("human_active",),
    "active": ("collecting", "confirming", "writing"),
    "resolved": ("resolved",),
    "closed": ("closed",),
    "opted_out": ("opted_out",),
}
Group = Literal[
    "all", "not_contacted", "needs_human", "with_team", "active", "resolved", "closed", "opted_out"
]


class Filters(BaseModel):
    brand: str = ""
    language: str = ""
    reason: str = ""
    source: str = ""
    q: str = Field(default="", max_length=60)


def _visible(request: Request, f: Filters) -> list[ColumnElement[bool]]:
    """Our own shipments, plus any other that has a chat (such as test-endpoint chats)."""
    own = Ndr.tenant_id == request.app.state.poll_tenant_id
    rules = [or_(own, Conversation.id.is_not(None))]
    if f.brand:
        rules.append(Ndr.brand == f.brand)
    if f.language:
        spoken = func.coalesce(Conversation.language, Ndr.preferred_language, "unknown")
        rules.append(spoken == f.language)
    if f.reason:
        rules.append(Ndr.reason_code == f.reason)
    if f.source:
        rules.append(Conversation.source == f.source)
    if q := f.q.strip():
        matches = [Ndr.awb.icontains(q, autoescape=True)]
        if not request.state.guest:  # finding a hidden name would reveal it
            matches.append(Ndr.customer_name.icontains(q, autoescape=True))
        rules.append(or_(*matches))
    return rules


def _joined(*columns: Any) -> Select:
    return select(*columns).select_from(Ndr).outerjoin(Conversation, Conversation.ndr_pk == Ndr.id)


@router.get("/shipments")
async def shipments(
    request: Request,
    filters: Annotated[Filters, Query()],
    group: Group = "all",
    page: Annotated[int, Query(ge=1)] = 1,
) -> dict[str, Any]:
    visible = _visible(request, filters)
    group_of = case(
        *((Conversation.state.in_(states), name) for name, states in GROUPS.items()),
        else_="not_contacted",
    )
    last_event = (
        select(func.max(Event.at)).where(Event.ndr_pk == Ndr.id).correlate(Ndr).scalar_subquery()
    )
    last_sender = (
        select(ChatMessage.sender)
        .where(ChatMessage.conversation_id == Conversation.id)
        .order_by(ChatMessage.id.desc())
        .limit(1)
        .correlate(Conversation)
        .scalar_subquery()
    )
    updated = func.coalesce(last_event, Ndr.attempted_at)
    # Whoever has waited longest for a person comes first.
    order = (updated.asc(),) if group == "needs_human" else (updated.desc(), Ndr.id.desc())
    in_group = [*visible] if group == "all" else [*visible, group_of == group]
    async with request.app.state.sessions() as session:
        counted = await session.execute(
            _joined(group_of.label("name"), func.count()).where(*visible).group_by("name")
        )
        counts = {name: n for name, n in counted}
        rows = await session.execute(
            _joined(
                Ndr.id, Ndr.awb, Ndr.brand, Ndr.reason_code, Ndr.customer_name,
                Ndr.preferred_language, Ndr.attempted_at, Conversation.id.label("conversation_id"),
                Conversation.language, Conversation.state, Conversation.outcome,
                Conversation.handoff_reason, Conversation.owner, Conversation.source,
                group_of.label("group"), updated.label("updated_at"),
                last_sender.label("last_sender"),
            )
            .where(*in_group)
            .order_by(*order)
            .limit(PAGE)
            .offset((page - 1) * PAGE)
        )  # fmt: skip
        return {
            "rows": [_shown_row(dict(r._mapping), request.state.guest) for r in rows],
            "counts": counts,
            "total": sum(counts.values()) if group == "all" else counts.get(group, 0),
            "page": page,
            "per_page": PAGE,
        }


def _shown_row(row: dict[str, Any], guest: bool) -> dict[str, Any]:
    if guest and is_private(row["source"]):
        row["customer_name"] = hide_name(row["customer_name"])
    return row


@router.get("/filters")
async def filter_options(request: Request) -> dict[str, list[str]]:
    visible = and_(*_visible(request, Filters()))
    async with request.app.state.sessions() as session:

        async def values(column: Any) -> list[str]:
            found = await session.scalars(_joined(column).where(visible).distinct())
            return sorted(v for v in found if v)

        return {"brands": await values(Ndr.brand), "reasons": await values(Ndr.reason_code)}


async def _find(request: Request, session: AsyncSession, ndr_id: int) -> tuple[Ndr, Any]:
    found = await session.execute(
        _joined(Ndr, Conversation)
        .where(Ndr.id == ndr_id, *_visible(request, Filters()))
        # Its automatic inner join would hide shipments without a chat.
        .options(lazyload(Conversation.ndr))
    )
    row = found.one_or_none()
    if row is None:
        raise HTTPException(404, "No such shipment")
    return row[0], row[1]


@router.get("/shipments/{ndr_id}")
async def shipment(ndr_id: int, request: Request) -> dict[str, Any]:
    async with request.app.state.sessions() as session:
        ndr, chat = await _find(request, session, ndr_id)
        messages, booking = [], None
        if chat:
            found = await session.scalars(
                select(ChatMessage)
                .where(ChatMessage.conversation_id == chat.id)
                .order_by(ChatMessage.id)
            )
            messages = [
                {"id": m.id, "sender": m.sender, "text": m.text, "at": m.created_at} for m in found
            ]
        writes = list(
            await session.scalars(
                select(TmsWrite).where(TmsWrite.ndr_pk == ndr.id).order_by(TmsWrite.id)
            )
        )
        saved = {w.action: w.payload for w in writes if w.status == "succeeded"}
        booking = saved.get("rto") and "return" or saved.get("reattempt")
        case = {
            "id": ndr.id,
            "awb": ndr.awb,
            "brand": ndr.brand,
            "items": [i.get("name", "") for i in ndr.items],
            "reason_code": ndr.reason_code,
            "courier_remark": ndr.courier_remark,
            "attempt_no": ndr.attempt_no,
            "attempted_at": ndr.attempted_at,
            "cod_amount": ndr.cod_amount,
            "paid_online": "payment-mode" in saved,
            "customer_name": ndr.customer_name,
            "phone_ending": ndr.customer_phone[-4:],
            # Later address changes are ours, because the TMS list keeps the old address.
            "address": {**ndr.address, **saved.get("address", {})},
            "address_corrected": "address" in saved,
            "booking": booking,
            "tms_pending": any(w.status == "pending" for w in writes),
            "conversation": chat
            and {
                "id": chat.id,
                "state": chat.state,
                "language": chat.language,
                "source": chat.source,
                "owner": chat.owner,
                "outcome": chat.outcome,
                "handoff_reason": chat.handoff_reason,
                "customer_link": f"/c/{chat_token(chat.id)}",
                "messages": messages,
            },
            "timeline": await read_timeline(session, ndr.tenant_id, ndr.awb),
            "read_only": False,
        }
        return hide_case(case) if request.state.guest else case


@router.post("/shipments/{ndr_id}/phone")
async def reveal_phone(ndr_id: int, request: Request, user: DeskUser) -> dict[str, str]:
    """Phones are hidden until someone asks, and the timeline remembers who did."""
    async with request.app.state.sessions.begin() as session:
        ndr, _ = await _find(request, session, ndr_id)
        record(session, ndr.id, "phone_viewed", by=user)
        return {"phone": ndr.customer_phone}


@router.post("/shipments/{ndr_id}/contact")
async def contact(ndr_id: int, request: Request) -> dict[str, bool]:
    async with request.app.state.sessions() as session:
        ndr, chat = await _find(request, session, ndr_id)
    if chat is None:
        try:
            await request.app.state.agent.contact(ndr, urgent=True)
        except TmsError:
            raise HTTPException(503, "The TMS is not responding. Please try again.") from None
    return {"ok": True}


# Actions in a chat


async def _agent(conversation_id: str, request: Request, user: DeskUser) -> Agent:
    async with request.app.state.sessions() as session:
        chat = await session.get(Conversation, conversation_id)
    if chat is None:
        raise HTTPException(404, "No such conversation")
    if request.state.guest:
        if is_private(chat.source):
            raise HTTPException(403, "Guests can only do this in demo chats.")
        if chat.state == "human_active" and not chat.owner.startswith(GUEST):
            raise HTTPException(403, f"{chat.owner} from the team has this chat.")
    return request.app.state.agent


ChatAgent = Annotated[Agent, Depends(_agent)]


def _refusal(error: StaffError) -> HTTPException:
    return HTTPException(409, {"code": error.code, "message": str(error)})


class TakeOver(BaseModel):
    force: bool = False


class Reply(BaseModel):
    text: str = Field(min_length=1, max_length=1000, pattern=r"\S")


class Book(BaseModel):
    action: Literal["reattempt"]
    date: dt.date
    slot: Literal["morning", "afternoon", "evening"]
    change_booking: bool = False


class FixAddress(BaseModel):
    action: Literal["address"]
    line1: str = Field(min_length=5, max_length=200)
    landmark: str = Field(default="", max_length=100)
    city: str = Field(default="", max_length=60)
    pincode: str = Field(pattern=r"^[0-9]{6}$")


class SimpleChange(BaseModel):
    action: Literal["payment-mode", "rto"]
    change_booking: bool = False


Change = Annotated[Book | FixAddress | SimpleChange, Field(discriminator="action")]


@router.post("/conversations/{conversation_id}/takeover")
async def take_over(
    conversation_id: str, body: TakeOver, agent: ChatAgent, user: DeskUser
) -> dict[str, bool]:
    try:
        await agent.take_over(conversation_id, user, force=body.force)
    except StaffError as error:
        raise _refusal(error) from None
    return {"ok": True}


@router.post("/conversations/{conversation_id}/messages")
async def reply(
    conversation_id: str, body: Reply, agent: ChatAgent, user: DeskUser
) -> dict[str, bool]:
    try:
        await agent.reply_as(conversation_id, user, body.text.strip())
    except StaffError as error:
        raise _refusal(error) from None
    return {"ok": True}


@router.post("/conversations/{conversation_id}/changes")
async def change(
    conversation_id: str, body: Change, agent: ChatAgent, user: DeskUser
) -> dict[str, str | None]:
    payload = body.model_dump(mode="json", exclude={"action", "change_booking"})
    if body.action == "payment-mode":
        payload = {"mode": "prepaid"}
    try:
        return await agent.act_as(
            conversation_id,
            user,
            body.action,
            payload,
            change_booking=getattr(body, "change_booking", False),
        )
    except StaffError as error:
        raise _refusal(error) from None


@router.post("/conversations/{conversation_id}/handback")
async def hand_back(conversation_id: str, agent: ChatAgent, user: DeskUser) -> dict[str, bool]:
    try:
        await agent.hand_back(conversation_id, user)
    except StaffError as error:
        raise _refusal(error) from None
    return {"ok": True}


@router.post("/conversations/{conversation_id}/finish")
async def finish(conversation_id: str, agent: ChatAgent, user: DeskUser) -> dict[str, bool]:
    try:
        await agent.finish(conversation_id, user)
    except StaffError as error:
        raise _refusal(error) from None
    return {"ok": True}


@router.get("/slots")
async def slots() -> list[dict[str, Any]]:
    """The slots a team member can book now."""
    now = datetime.now(UTC)
    today = calendar.today(now)
    days = [today.fromordinal(today.toordinal() + n) for n in range(calendar.DAYS_AHEAD + 1)]
    options = [
        {"date": d, "slots": [s for s in calendar.SLOT_STARTS if calendar.is_bookable(d, s, now)]}
        for d in days
    ]
    return [o for o in options if o["slots"]]


@router.get("/metrics")
async def metrics(
    request: Request,
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    brand: str = "",
    source: str = "",
) -> dict[str, Any]:
    scope = Scope(request.app.state.poll_tenant_id, brand, source)
    async with request.app.state.sessions() as session:
        return await read_metrics(session, scope, datetime.now(UTC), days)


@router.get("/connection")
async def connection(request: Request) -> dict[str, Any]:
    """How we heard about deliveries that failed in the last 24 hours."""
    tenant_id = request.app.state.poll_tenant_id
    async with request.app.state.sessions() as session:
        tenant = await session.get(Tenant, tenant_id)
        last_event = await session.scalar(select(func.max(WebhookEvent.received_at)))
        waiting = await session.scalar(
            select(func.count()).select_from(WebhookEvent).where(WebhookEvent.status == "waiting")
        )
        rows = await session.execute(
            select(Ndr.found_by, func.count())
            .join(Tenant, Tenant.id == Ndr.tenant_id)
            .where(
                Ndr.tenant_id == tenant_id,
                Ndr.attempted_at >= datetime.now(UTC) - dt.timedelta(hours=24),
                Ndr.attempted_at >= Tenant.created_at,
            )
            .group_by(Ndr.found_by)
        )
        found = {name: n for name, n in rows}
    return {
        "registered_at": tenant and tenant.webhook_registered_at,
        "last_event_at": last_event,
        "waiting": waiting,
        "by_webhook": found.get("webhook", 0),
        "by_polling": found.get("poll", 0),
    }


# Brand settings


class BrandChange(BaseModel):
    brand: str = Field(min_length=1, max_length=100)
    tone: Tone
    languages: set[Language] = Field(min_length=1)
    actions: set[Action]


@router.get("/brands")
async def brands(request: Request) -> dict[str, Any]:
    names = (await filter_options(request))["brands"]
    async with request.app.state.sessions() as session:
        saved = await session.scalars(
            select(BrandSettings).where(BrandSettings.tenant_id == request.app.state.poll_tenant_id)
        )
        changed = {s.brand: s for s in saved}
    default = BrandRules()

    def shown(name: str) -> dict[str, Any]:
        rules = changed.get(name)
        return {
            "brand": name,
            "tone": rules.tone if rules else default.tone,
            "languages": rules.languages if rules else default.languages,
            "actions": rules.actions if rules else default.actions,
            "updated_by": rules and rules.updated_by,
            "updated_at": rules and rules.updated_at,
        }

    def example(tone: str) -> list[str]:
        slot = {"date": "Monday, 28 December", "slot": "evening"}
        hello = say("hello", "en", tone, name="Asha")
        order = {"brand": "{brand}", "item": "Kurta"}  # the page fills in the name
        return [
            say("open_CUSTOMER_NOT_REACHABLE", "en", tone, hello=hello, **order),
            f"{say('part_reattempt', 'en', tone, **slot)} {say('confirm_question', 'en', tone)}",
            say("done_reattempt", "en", tone, **slot),
        ]

    return {"brands": [shown(n) for n in names], "examples": {t: example(t) for t in TONES}}


@router.post("/brands")
async def change_brand(body: BrandChange, request: Request, user: DeskUser) -> dict[str, bool]:
    """Applies from the agent's next message, in open chats too."""
    if body.brand not in (await filter_options(request))["brands"]:
        raise HTTPException(404, "No such brand")
    values = {
        "tone": body.tone,
        "languages": sorted(body.languages),
        "actions": sorted(body.actions),
        "updated_by": user,
        "updated_at": datetime.now(UTC),
    }
    key = {"tenant_id": request.app.state.poll_tenant_id, "brand": body.brand}
    async with request.app.state.sessions.begin() as session:
        await session.execute(
            insert(BrandSettings)
            .values(**key, **values)
            .on_conflict_do_update(index_elements=["tenant_id", "brand"], set_=values)
        )
    return {"ok": True}


# Live updates


class Pulse:
    """One small query every 2 seconds, shared by every open console."""

    def __init__(self) -> None:
        self._at = 0.0
        self._value = ""
        self._lock = asyncio.Lock()

    async def read(self, sessions: Any) -> str:
        async with self._lock:
            if time.monotonic() - self._at >= 2:
                async with sessions() as session:
                    event = await session.scalar(select(func.max(Event.id)))
                    ndr = await session.scalar(select(func.max(Ndr.id)))
                self._value, self._at = f"{event or 0}-{ndr or 0}", time.monotonic()
            return self._value


pulse = Pulse()


@router.get("/stream")
async def stream(request: Request) -> StreamingResponse:
    """Tells the console that something changed; the console then reloads what it shows.

    The first message always arrives, so a reconnected console catches up at once.
    """

    async def changes() -> AsyncIterator[str]:
        seen, last_sent = None, 0.0
        until = time.monotonic() + STREAM_SECONDS
        while time.monotonic() < until and not await request.is_disconnected():
            version = await pulse.read(request.app.state.sessions)
            if version != seen or time.monotonic() - last_sent > 15:
                seen, last_sent = version, time.monotonic()
                yield f"data: {json.dumps({'version': version})}\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(
        changes(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )
