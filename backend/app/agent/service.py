"""Runs a conversation: understand, propose, confirm, write to the TMS, tell the customer.

The customer's data changes only after a clear yes to an exact proposal.
"""

import asyncio
import logging
import re
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from weakref import WeakValueDictionary

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import calendar
from app.agent.address import (
    AddressParts,
    city_for,
    mentions_address,
    parse_address,
    without_city,
)
from app.agent.llm import Reader, Reading
from app.agent.masking import mask, may_contain_address
from app.agent.rules import Message, detect_language, read_message
from app.agent.templates import date_name, say, slot_name
from app.brands import BrandRules, read_rules
from app.config import get_settings
from app.models import AiCall, ChatMessage, Conversation, Ndr, OptOut, Proposal, Tenant, TmsWrite
from app.safety import makes_promise
from app.security import fingerprint
from app.timeline import record
from app.tms.client import TmsClient, TmsError, TmsRejected, TmsUnavailable
from app.tms.ingest import Sessions
from app.tms.registry import TmsRegistry
from app.tms.writes import CLOSING, OPEN_STATUS, ConflictingWrite, plan_write, send_write

log = logging.getLogger(__name__)

ENDED = ("resolved", "closed")
WITH_HUMAN = ("needs_human", "human_active")
MAX_UNCLEAR = 2
MAX_BAD_PINCODES = 3
MAX_ADDRESS_ASKS = 3  # for a customer who answers, but never with the address
MAX_AI_CALLS = 8  # in one chat, so nobody can use up the daily free quota
MIN_LINE1 = 5  # the TMS refuses shorter ones
OUTCOMES = {
    "reattempt": "reattempt",
    "address": "address_update",
    "payment-mode": "prepaid",
    "rto": "rto",
}
# What each failure reason needs from the customer first
FIRST_QUESTION = {
    "ADDRESS_ISSUE": "address",
    "CUSTOMER_REFUSED": "refused",
    "COD_NOT_READY": "payment",
}
# How we describe our last question to the AI
QUESTION_FOR_AI = {
    "slot": "Which day and time (morning, afternoon or evening) should we deliver?",
    "refused": "The parcel was refused. Do you want it delivered again, or returned?",
    "payment": "Cash was not ready. Do you want to pay online, or choose another day?",
    "confirm": "We described a change and asked: is this correct?",
    "change": "What should we change?",
}


class StaffError(Exception):
    """Something a team member may not do now. The message is shown to them."""

    def __init__(self, message: str, *, code: str = "refused") -> None:
        super().__init__(message)
        self.code = code


class Agent:
    def __init__(
        self,
        sessions: Sessions,
        registry: TmsRegistry,
        reader: Reader | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._registry = registry
        self._reader = reader
        self._now = now
        # One message at a time per chat. We run a single process, so this is enough.
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    def lock(self, conversation_id: str) -> asyncio.Lock:
        return self._locks.setdefault(conversation_id, asyncio.Lock())

    async def start(self, ndr: Ndr, source: str) -> Conversation:
        """Open the conversation for an NDR, or return the one it already has."""
        language = ndr.preferred_language if ndr.preferred_language in ("en", "hi", "ta") else None
        async with self._sessions.begin() as session:
            rules = await read_rules(session, ndr.tenant_id, ndr.brand)
            created = await session.scalar(
                insert(Conversation)
                .values(
                    id=uuid.uuid4().hex,
                    ndr_pk=ndr.id,
                    source=source,
                    language=rules.speak(language or "en"),
                    state="collecting",
                    question=_first_question(ndr.reason_code, rules),
                    details={},
                    unclear_count=0,
                    reminded=False,
                )
                .on_conflict_do_nothing(index_elements=["ndr_pk"])
                .returning(Conversation.id)
            )
            chat = await session.scalar(select(Conversation).where(Conversation.ndr_pk == ndr.id))
            if created:
                if await _is_blocked(session, ndr, source):
                    chat.state = "opted_out"
                    return chat
                record(session, ndr.id, "started", source=source)
                turn = await self._turn(session, chat)
                await turn.open(language)
            return chat

    async def receive(self, conversation_id: str, text: str) -> list[str]:
        """Handle one customer message. Returns our replies once any TMS write is done."""
        async with self.lock(conversation_id):
            async with self._sessions.begin() as session:
                chat = await session.get_one(Conversation, conversation_id)
                turn = await self._turn(session, chat)
                await turn.save_message("customer", text[:4000])
                await turn.handle(text[:4000])
            replies = turn.replies
            if turn.confirmed_proposal:
                replies += await self._complete(turn.confirmed_proposal, tell_if_slow=True)
            if turn.opted_out_write:  # waits in the queue if an earlier write is unfinished
                await send_write(self._sessions, self._registry, turn.opted_out_write)
            return replies

    async def nudge_silent(self) -> None:
        """Remind each silent customer once, then hand the chat to the desk."""
        async with self._sessions() as session:
            ids = await session.scalars(
                select(Conversation.id)
                .where(Conversation.nudge_at <= self._now())
                .order_by(Conversation.nudge_at)
                .limit(50)
            )
            due = list(ids)
        for conversation_id in due:
            async with self.lock(conversation_id), self._sessions.begin() as session:
                chat = await session.get_one(Conversation, conversation_id)
                # The customer may have replied while we waited for the lock.
                if chat.nudge_at and chat.nudge_at <= self._now():
                    await (await self._turn(session, chat)).nudge()

    async def finish_waiting_proposals(self) -> None:
        """After an outage or crash: finish confirmed changes and tell the customer."""
        async with self._sessions() as session:
            waiting = await session.execute(
                select(Proposal.id, Proposal.conversation_id)
                .where(Proposal.status == "confirmed")
                .limit(20)
            )
            pairs = waiting.all()
        for proposal_id, conversation_id in pairs:
            lock = self.lock(conversation_id)
            if not lock.locked():  # otherwise the customer's own request is finishing it
                async with lock:
                    await self._complete(proposal_id, tell_if_slow=False)

    async def start_outreach(self, tenant_id: int) -> None:
        """Contact customers with recent failures, newest first, unless already handled."""
        oldest = self._now() - timedelta(hours=get_settings().outreach_max_age_hours)
        async with self._sessions() as session:
            ndrs = await session.scalars(
                select(Ndr)
                .outerjoin(Conversation, Conversation.ndr_pk == Ndr.id)
                .join(Tenant, Tenant.id == Ndr.tenant_id)
                .where(
                    Ndr.tenant_id == tenant_id,
                    Ndr.attempted_at >= oldest,
                    # The desk may already be working on what failed before we connected.
                    Ndr.attempted_at >= Tenant.created_at,
                    Conversation.id.is_(None),
                )
                .order_by(Ndr.attempted_at.desc())
                .limit(20)
            )
            batch = list(ndrs)
        for ndr in batch:
            try:
                await self.contact(ndr, urgent=False)
            except TmsError as exc:
                log.warning("Could not check %s before contact: %s", ndr.awb, exc)

    async def contact(self, ndr: Ndr, *, urgent: bool) -> None:
        """Write to the customer, unless the shipment is already handled."""
        shipment = await self._client(ndr).get_shipment(ndr.awb, urgent=urgent)
        if shipment.get("status") == OPEN_STATUS:
            await self.start(ndr, "outreach")
        else:
            await self._skip(ndr, str(shipment.get("status")))

    # What a team member can do in the console

    async def take_over(self, conversation_id: str, user: str, *, force: bool = False) -> None:
        """The agent stays silent from here. Waits for a reply that is being prepared."""
        async with self.lock(conversation_id), self._sessions.begin() as session:
            chat = await session.get_one(Conversation, conversation_id)
            if chat.state == "opted_out":
                raise StaffError("This customer asked for no more messages.")
            if chat.owner and chat.owner != user and not force:
                raise StaffError(f"{chat.owner} has this chat.", code="owned")
            if chat.owner == user:
                return
            turn = await self._turn(session, chat)
            await turn.become_human(user)

    async def reply_as(self, conversation_id: str, user: str, text: str) -> None:
        async with self.lock(conversation_id), self._sessions.begin() as session:
            chat = await self._owned(session, conversation_id, user)
            if await _is_blocked(session, chat.ndr, chat.source):
                raise StaffError("This customer asked for no more messages.")
            if makes_promise(text):
                raise StaffError(
                    "This sounds like a refund or discount, and nobody may promise one. "
                    "Please change the wording."
                )
            turn = await self._turn(session, chat)
            await turn.save_message("human", text, by=user)

    async def act_as(
        self,
        conversation_id: str,
        user: str,
        action: str,
        payload: dict[str, Any],
        *,
        change_booking: bool = False,
    ) -> dict[str, str | None]:
        """A TMS change by a team member. Same checks and same safe write as the agent's."""
        async with self.lock(conversation_id):
            async with self._sessions.begin() as session:
                chat = await self._owned(session, conversation_id, user)
                turn = await self._turn(session, chat)
                proposal_id = await turn.staff_change(user, action, payload, change_booking)
            await self._complete(proposal_id, tell_if_slow=True)
            async with self._sessions() as session:
                write = await session.scalar(
                    select(TmsWrite).where(TmsWrite.request_id == f"proposal:{proposal_id}:0")
                )
            if write is None:
                raise StaffError("Another change of this kind already exists for this shipment.")
            return {"status": write.status, "error_code": write.error_code}

    async def hand_back(self, conversation_id: str, user: str) -> None:
        async with self.lock(conversation_id), self._sessions.begin() as session:
            chat = await self._owned(session, conversation_id, user)
            await (await self._turn(session, chat)).return_to_agent(user)

    async def finish(self, conversation_id: str, user: str) -> None:
        async with self.lock(conversation_id), self._sessions.begin() as session:
            chat = await self._owned(session, conversation_id, user)
            await (await self._turn(session, chat)).finish(user)

    async def _owned(self, session: AsyncSession, conversation_id: str, user: str) -> Conversation:
        chat = await session.get_one(Conversation, conversation_id)
        if chat.state == "opted_out":
            raise StaffError("This customer asked for no more messages.")
        if chat.state != "human_active" or chat.owner != user:
            holder = f"{chat.owner} has this chat now." if chat.owner else "Take over first."
            raise StaffError(holder, code="not_owner")
        return chat

    async def _skip(self, ndr: Ndr, status: str) -> None:
        """The desk or courier was faster. Remember it, so we do not check again."""
        async with self._sessions.begin() as session:
            session.add(
                Conversation(
                    id=uuid.uuid4().hex,
                    ndr_pk=ndr.id,
                    source="outreach",
                    language="en",
                    state="closed",
                    outcome="already_handled",
                )
            )
            record(session, ndr.id, "skipped", status=status)

    async def _turn(self, session: AsyncSession, chat: Conversation) -> "Turn":
        rules = await read_rules(session, chat.ndr.tenant_id, chat.ndr.brand)
        return Turn(self, session, chat, self._client(chat.ndr), rules)

    def _client(self, ndr: Ndr) -> TmsClient:
        return self._registry.client_for(ndr.tenant)

    async def _complete(self, proposal_id: int, *, tell_if_slow: bool) -> list[str]:
        """Send each confirmed change in order, then report. Safe to call again."""
        done: list[TmsWrite] = []
        failed: TmsWrite | None = None
        conflict = False
        just_checked = False  # one look at the shipment is enough for all changes
        async with self._sessions() as session:
            proposal = await session.get_one(Proposal, proposal_id)
            if proposal.status != "confirmed":
                return []
        for number, action in enumerate(proposal.actions):
            try:
                async with self._sessions.begin() as session:
                    chat = await session.get_one(Conversation, proposal.conversation_id)
                    write = await plan_write(
                        session,
                        chat.ndr,
                        action["action"],
                        action["payload"],
                        request_id=f"proposal:{proposal_id}:{number}",
                        after_id=action.get("after_id"),
                    )
            except ConflictingWrite:
                conflict = True
                break
            waiting = write.status == "pending" and write.next_attempt_at > datetime.now(UTC)
            if write.status == "pending" and (tell_if_slow or not waiting):
                write = await send_write(
                    self._sessions, self._registry, write.id, check_first=not just_checked
                )
                just_checked = True
            if write.status == "pending":
                return await self._report_slow(proposal.conversation_id) if tell_if_slow else []
            if write.status == "rejected":
                failed = write
                break
            done.append(write)

        async with self._sessions.begin() as session:
            claimed = await session.scalar(
                update(Proposal)
                .where(Proposal.id == proposal_id, Proposal.status == "confirmed")
                .values(status="done")
                .returning(Proposal.id)
            )
            if claimed is None:
                return []
            chat = await session.get_one(Conversation, proposal.conversation_id)
            turn = await self._turn(session, chat)
            await turn.report(done, failed, conflict)
            return turn.replies

    async def _report_slow(self, conversation_id: str) -> list[str]:
        async with self._sessions.begin() as session:
            chat = await session.get_one(Conversation, conversation_id)
            turn = await self._turn(session, chat)
            await turn.send(say("in_progress", chat.language))
            return turn.replies


async def _is_blocked(session: AsyncSession, ndr: Ndr, source: str) -> bool:
    """The gate that every outgoing message passes."""
    same_phone = (
        (OptOut.tenant_id == ndr.tenant_id)
        & (OptOut.phone_fingerprint == fingerprint(ndr.customer_phone))
        & OptOut.blocks_phone
    )
    rule = OptOut.ndr_pk == ndr.id
    if source == "outreach":
        rule = or_(rule, same_phone)
    return await session.scalar(select(func.count()).select_from(OptOut).where(rule)) > 0


class Turn:
    """One step of one conversation, inside one database transaction."""

    def __init__(
        self,
        agent: Agent,
        session: AsyncSession,
        chat: Conversation,
        client: TmsClient,
        rules: BrandRules,
    ) -> None:
        self._agent = agent
        self._session = session
        self._chat = chat
        self._ndr = chat.ndr
        self._client = client
        self._rules = rules
        self._now = agent._now()
        self._notes: list[str] = []  # short remarks sent before the next question
        self._message_id: int | None = None  # the customer message we are answering
        self._read_by = "rules"
        self._language_known = False
        self.replies: list[str] = []
        self.confirmed_proposal: int | None = None
        self.opted_out_write: int | None = None

    # Sending

    async def send(self, *parts: str) -> None:
        text = " ".join(p for p in (*self._notes, *parts) if p)
        self._notes = []
        if not text or await _is_blocked(self._session, self._ndr, self._chat.source):
            return
        if makes_promise(text):
            # Our own wording never does this, so it came from a typed address or a name.
            log.error("Stopped a message with a promise in conversation %s", self._chat.id)
            await self._to_human("promise_blocked")
            return
        await self.save_message("agent", text)
        self.replies.append(text)
        self._schedule_nudge()

    async def save_message(self, sender: str, text: str, by: str | None = None) -> None:
        message = ChatMessage(conversation_id=self._chat.id, sender=sender, text=text)
        self._session.add(message)
        await self._session.flush()
        if sender == "customer":
            self._message_id = message.id
        await self._record("message", message_id=message.id, **({"by": by} if by else {}))

    async def _record(self, kind: str, **data: Any) -> None:
        record(self._session, self._ndr.id, kind, **data)
        await self._session.flush()  # keeps the events in the order they happened

    def _schedule_nudge(self) -> None:
        """Only while we are waiting for an answer."""
        chat, settings = self._chat, get_settings()
        if chat.state in ("collecting", "confirming"):
            wait = (
                settings.handoff_after_minutes if chat.reminded else settings.reminder_after_minutes
            )
            chat.nudge_at = self._now + timedelta(minutes=wait)
        else:
            chat.nudge_at = None

    def _say(self, key: str, **values: Any) -> str:
        return say(key, self._chat.language, self._rules.tone, **values)

    async def open(self, known_language: str | None) -> None:
        ndr = self._ndr
        key = f"open_{ndr.reason_code}"
        if self._chat.question != FIRST_QUESTION.get(ndr.reason_code, "slot"):
            key = "open_OTHER"  # the usual opening offers something this brand does not allow
        name = ndr.customer_name.split()[0] if ndr.customer_name.strip() else ""
        values = {
            "brand": ndr.brand,
            "item": ndr.items[0]["name"] if ndr.items else "parcel",
            "amount": ndr.cod_amount,
        }
        languages = [known_language] if known_language else ["en", self._regional_language()]
        tone = self._rules.tone
        for language in dict.fromkeys(map(self._rules.speak, languages)):
            values["hello"] = say("hello", language, tone, name=name).strip()
            try:
                text = say(key, language, tone, **values)
            except KeyError:  # the TMS accepts reasons we do not know
                text = say("open_OTHER", language, tone, **values)
            await self.send(text, say("stop_hint", language))

    def _regional_language(self) -> str:
        city = (self._ndr.address.get("city") or "").lower()
        return "ta" if city in ("chennai", "coimbatore") else "hinglish"

    async def nudge(self) -> None:
        chat = self._chat
        if await self._stopped_elsewhere():
            return
        if chat.reminded:
            chat.outcome = chat.outcome or "no_reply"
            await self._to_human("no_reply", tell=False)
            return
        chat.reminded = True
        await self._record("reminded")
        proposal = await self._open_proposal()
        question = self._describe(proposal.actions) if proposal else self._question_text()
        await self.send(self._say("reminder", brand=self._ndr.brand), question)

    async def _stopped_elsewhere(self) -> bool:
        """The customer sent STOP in a chat about another parcel, so this one ends too."""
        if not await _is_blocked(self._session, self._ndr, self._chat.source):
            return False
        await self._replace_open_proposal()
        self._chat.state = "opted_out"
        self._chat.nudge_at = None
        self._chat.outcome = self._chat.outcome or "opt_out"
        await self._record("opted_out")
        return True

    # A team member's steps

    async def become_human(self, user: str) -> None:
        await self._replace_open_proposal()
        chat = self._chat
        previous, chat.owner = chat.owner, user
        chat.state = "human_active"
        chat.nudge_at = None
        await self._record("taken_over", by=user, previous=previous)

    async def booking(self) -> TmsWrite | None:
        """The slot or return that we have saved in the TMS and that still counts."""
        return await self._session.scalar(
            select(TmsWrite)
            .where(
                TmsWrite.ndr_pk == self._ndr.id,
                TmsWrite.action.in_(CLOSING),
                TmsWrite.status == "succeeded",
            )
            .order_by(TmsWrite.id.desc())
            .limit(1)
        )

    async def staff_change(
        self, user: str, action: str, payload: dict[str, Any], change_booking: bool
    ) -> int:
        """Check the change and queue it like a confirmed proposal. Returns the proposal."""
        unfinished = await self._session.scalar(
            select(TmsWrite.id).where(TmsWrite.ndr_pk == self._ndr.id, TmsWrite.status == "pending")
        )
        waiting = await self._session.scalar(
            select(Proposal.id).where(
                Proposal.conversation_id == self._chat.id, Proposal.status == "confirmed"
            )
        )
        if unfinished or waiting:
            raise StaffError("An earlier change is still on its way to the TMS. Please wait.")
        if action == "reattempt":
            day = date.fromisoformat(payload["date"])
            if not calendar.is_bookable(day, payload["slot"], self._now):
                raise StaffError("Choose a slot from now to 3 days ahead, but not a Sunday.")
            payload = {**payload, "note": f"Booked by {user}"}
        elif action == "address":
            payload = await self._checked_address(payload)
        elif action == "rto":
            payload = {"reason": f"Return confirmed by {user} ({self._ndr.reason_code})"}

        booking = await self.booking()
        if booking and booking.action == "rto":
            raise StaffError("This parcel is already going back to the seller.")
        if booking and action in CLOSING:
            booked_day = date_name(date.fromisoformat(booking.payload["date"]), "en")
            slot = f"{booked_day}, {booking.payload['slot']}"
            if action == "reattempt" and all(
                booking.payload[k] == payload[k] for k in ("date", "slot")
            ):
                raise StaffError(f"{slot} is already booked.")
            if not change_booking:
                raise StaffError(
                    f"{slot} is already booked. If you change it, the TMS records a second "
                    "booking.",
                    code="booked",
                )
        step: dict[str, Any] = {"action": action, "payload": payload}
        if booking:
            step["after_id"] = booking.id
        await self._replace_open_proposal()
        proposal = Proposal(
            conversation_id=self._chat.id,
            actions=[step],
            status="confirmed",
            confirmed_at=self._now,
        )
        self._session.add(proposal)
        await self._session.flush()
        await self._record("staff_change", proposal_id=proposal.id, by=user)
        return proposal.id

    async def _checked_address(self, payload: dict[str, Any]) -> dict[str, Any]:
        problem = await self._pincode_problem(payload["pincode"])
        if problem:
            raise StaffError(
                {
                    "unavailable": "The TMS could not check this pincode. Please try again.",
                    "bad_pincode": "This is not a valid pincode.",
                    "unserviceable": "Dellivery does not deliver to this pincode.",
                }[problem]
            )
        address = {k: v for k, v in payload.items() if v}
        if not address.get("city") and (city := city_for(address["pincode"])):
            address["city"] = city
        return address

    async def return_to_agent(self, user: str) -> None:
        """The agent carries on: with the next question, or by waiting if all is booked."""
        chat = self._chat
        chat.owner = chat.handoff_reason = None
        chat.unclear_count = 0
        chat.reminded = False
        await self._record("handed_back", by=user)
        if await self.booking():
            chat.state = "resolved"
        else:
            chat.state = "collecting"
            await self._next_step()

    async def finish(self, user: str) -> None:
        chat = self._chat
        chat.state = "resolved" if await self.booking() else "closed"
        chat.owner = None
        chat.outcome = chat.outcome or "closed_by_team"
        await self._record("finished", by=user)

    # Understanding

    async def handle(self, text: str) -> None:
        chat = self._chat
        chat.nudge_at = None
        message = read_message(text, calendar.today(self._now))
        language = detect_language(text)
        if language == "en" and re.search(r"\d", text) and mentions_address(text):
            language = None  # people type addresses in English, whatever they speak
        if language:
            chat.language = self._rules.speak(language)
            self._language_known = True

        if chat.state == "opted_out" or await self._stopped_elsewhere():
            return
        if message.stop:
            await self._record_understood(message)
            await self._opt_out()
            return
        if chat.state in WITH_HUMAN:
            return  # saved for the person who handles this chat
        if chat.state == "writing":
            # Their confirmed change is still on its way to the TMS.
            if not message.yes:
                await self._to_human("message_during_update")
            return

        parts = self._read_address(text, message)
        if not parts and (message.partial or not message.understood):
            await self._ask_ai(text, message)
        await self._record_understood(message, parts)
        if message.stop:
            await self._opt_out()
            return
        if chat.state in ENDED:
            await self._after_end(message, parts)
        else:
            await self._decide(message, parts)

    async def _record_understood(self, message: Message, parts: AddressParts | None = None) -> None:
        names = (
            "stop", "human", "discount", "pay_online", "pay_cash", "wants_return", "wants_delivery",
            "abuse", "off_topic", "address_fine", "wants_address", "yes", "no", "greeting",
            "too_late",
        )  # fmt: skip
        found = [n.replace("_", " ") for n in names if getattr(message, n)]
        if message.day:
            found.append(f"day {message.day.isoformat()}")
        if message.slot:
            found.append(f"slot {message.slot}")
        if parts:
            found += [f"new {n}" for n in ("line1", "landmark", "pincode") if getattr(parts, n)]
        await self._record("understood", message_id=self._message_id, found=found, by=self._read_by)

    def _read_address(self, text: str, message: Message) -> AddressParts:
        chat = self._chat
        waiting = chat.question if chat.question in ("line1", "landmark", "pincode") else ""
        if chat.question == "address":
            waiting = "address"
        simple = message.yes or message.no or message.address_fine or message.off_topic
        other = (
            message.day or message.slot or message.human or message.discount or message.abuse
            or message.wants_return or message.pay_online or message.unsure or message.greeting
        )  # fmt: skip
        if simple or (other and not mentions_address(text)):
            return AddressParts()
        if not waiting and not mentions_address(text):
            return AddressParts()
        parts = parse_address(text, waiting)
        if parts and parts.line1 and not (parts.pincode or parts.landmark or waiting):
            # Text such as "I am at my house number 5 till Friday" is too weak alone.
            if self._ndr.reason_code != "ADDRESS_ISSUE":
                return AddressParts()
        if parts:
            # Numbers inside an address are not delivery dates or times.
            if not (message.day and message.slot):
                message.day = message.slot = None
            message.unsure = False
        return parts

    async def _ask_ai(self, text: str, message: Message) -> None:
        """Fill in what the rules could not. If AI cannot help, the rules' reading stays."""
        reader, ndr = self._agent._reader, self._ndr
        if reader is None or may_contain_address(text, self._chat.question):
            return
        used = await self._session.scalar(
            select(func.count()).where(AiCall.conversation_id == self._chat.id)
        )
        if used >= MAX_AI_CALLS:
            return
        on_file = [str(ndr.address.get(k) or "") for k in ("line1", "landmark", "city")]
        masked = mask(text, ndr.customer_name, *on_file)
        question = QUESTION_FOR_AI.get(self._chat.question, QUESTION_FOR_AI["slot"])
        reading, usage = await reader.read(masked, question)
        if usage:
            self._session.add(
                AiCall(
                    conversation_id=self._chat.id,
                    model=usage.model,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    milliseconds=usage.milliseconds,
                )
            )
        if reading and not (reading.intent == "unclear" and message.understood):
            self._read_by = usage.model if usage else "an earlier answer"
            self._apply_reading(message, reading)
            if not self._language_known and reading.intent != "unclear":
                self._chat.language = self._rules.speak(reading.language)

    def _apply_reading(self, message: Message, reading: Reading) -> None:
        found_day, found_slot = message.day, message.slot
        for name in (
            "human",
            "discount",
            "pay_online",
            "pay_cash",
            "wants_return",
            "wants_delivery",
        ):
            setattr(message, name, False)
        message.abuse = message.off_topic = message.yes = message.no = message.greeting = False
        message.unsure = reading.intent == "unclear"
        flags = {
            "confirm": "yes",
            "deny": "no",
            "reschedule": "wants_delivery",
            "pay_online": "pay_online",
            "return_parcel": "wants_return",
            "wants_discount_or_refund": "discount",
            "stop_messages": "stop",
            "abuse": "abuse",
            "off_topic": "off_topic",
            "needs_human": "human",
        }
        if reading.intent in flags:
            setattr(message, flags[reading.intent], True)
        if reading.intent == "give_address":
            message.wants_address = True
        if reading.intent == "reschedule":
            message.day, message.too_late = self._day_from(reading.day)
            message.slot = None if reading.slot == "none" else reading.slot
            if not message.too_late:  # keep a detail that only the rules found
                message.day = message.day or found_day
            message.slot = message.slot or found_slot
        else:
            # Never let a side remark change a delivery date.
            message.day = message.slot = None
            message.too_late = False

    def _day_from(self, name: str) -> tuple[date | None, bool]:
        today = calendar.today(self._now)
        ahead = {"today": 0, "tomorrow": 1, "day_after_tomorrow": 2, "in_three_days": 3}
        weekdays = "monday tuesday wednesday thursday friday saturday sunday".split()
        if name in ahead:
            return today + timedelta(days=ahead[name]), False
        if name in weekdays:
            return calendar.resolve_weekday(weekdays.index(name), self._now), False
        return None, name == "later"

    # Deciding

    async def _decide(self, message: Message, parts: AddressParts) -> None:
        chat = self._chat
        proposal = await self._open_proposal()
        has_slot = bool(message.day or message.slot or message.too_late)
        has_request = bool(
            parts or has_slot or message.pay_online or message.pay_cash or message.wants_return
            or message.wants_delivery or message.address_fine or message.wants_address
        )  # fmt: skip

        if message.human:
            await self._to_human("customer_asked")
        elif message.abuse and not has_request:
            await self._close_politely()
        elif message.discount and not has_request:
            await self._refuse_discount(proposal)
        elif message.off_topic and not has_request:
            self._notes.append(self._say("redirect"))
            await self._repeat_question(proposal)
        elif message.unsure or not (has_request or message.yes or message.no or message.greeting):
            await self._not_understood(proposal)
        else:
            chat.unclear_count = 0
            if message.discount:
                self._notes.append(self._say("no_promise"))
            if has_request:
                await self._handle_request(message, parts, proposal)
            elif message.yes and proposal:
                await self._confirm(proposal)
            elif message.yes:
                await self._yes_without_proposal()
            elif message.no:
                await self._no(proposal)
            else:
                await self._repeat_question(proposal)

    async def _handle_request(
        self, message: Message, parts: AddressParts, proposal: Proposal | None
    ) -> None:
        if message.wants_return:
            await self._propose([{"action": "rto", "payload": {"reason": self._return_reason()}}])
            return

        if message.pay_online and "payment-mode" not in self._rules.actions:
            self._notes.append(self._say("no_prepaid"))
            message.pay_online = False
        # A new detail changes the proposal the customer is looking at.
        details = dict(self._chat.details)
        returning = proposal and any(a["action"] == "rto" for a in proposal.actions)
        if message.pay_online:
            details["prepaid"] = True
        if message.pay_cash:
            if details.get("prepaid_done"):  # the TMS cannot switch back to cash
                await self._to_human("change_after_booking")
                return
            details.pop("prepaid", None)
        if message.address_fine:
            details["address_ok"] = True
        if message.day or message.too_late:
            details.pop("day", None)
            details.update(self._choose_day(message))
        if message.slot:
            details["slot"] = message.slot
        self._chat.details = details

        if parts or message.wants_address:
            if not await self._collect_address(parts):
                return
        await self._next_step(wants_delivery=message.wants_delivery or bool(returning))

    def _choose_day(self, message: Message) -> dict[str, str]:
        """Keep an allowed day, or the nearest one with a reason."""
        slot = message.slot or self._chat.details.get("slot")
        today = calendar.today(self._now)
        wanted = message.day or today + timedelta(days=30)
        if calendar.is_bookable(wanted, slot, self._now):
            return {"day": wanted.isoformat()}
        nearest = calendar.nearest_bookable(wanted, slot, self._now)
        if wanted == today:
            reason = "slot_passed"
        elif wanted > today + timedelta(days=calendar.DAYS_AHEAD):
            reason = "too_far"
        else:
            reason = "not_sunday"
        if today.weekday() == calendar.SUNDAY and wanted == today:
            reason = "not_sunday"
        self._notes.append(self._say(reason, date=date_name(nearest, self._chat.language)))
        return {"day": nearest.isoformat()}

    async def _next_step(self, *, wants_delivery: bool = False) -> None:
        """Propose what we have, or ask for the next missing piece."""
        details = dict(self._chat.details)
        actions = []
        address = details.get("address")
        if address:
            actions.append({"action": "address", "payload": address})
        if details.get("prepaid") and not details.get("prepaid_done"):
            actions.append({"action": "payment-mode", "payload": {"mode": "prepaid"}})

        needs_address = (
            self._ndr.reason_code == "ADDRESS_ISSUE"
            and not address
            and not details.get("address_ok")
        )
        day, slot = details.get("day"), details.get("slot")
        if day and slot and not needs_address:
            if not calendar.is_bookable(date.fromisoformat(day), slot, self._now):
                # The day came first and the slot, now known, has already passed.
                message = Message(day=date.fromisoformat(day), slot=slot)
                day = self._choose_day(message)["day"]
                details["day"] = day
                self._chat.details = details
            actions.append(
                {
                    "action": "reattempt",
                    "payload": {"date": day, "slot": slot, "note": "Confirmed by customer on chat"},
                }
            )
        if actions:
            await self._propose(actions)
        elif needs_address:
            asks = details.get("address_asks", 0) + 1
            self._chat.details = {**details, "address_asks": asks}
            draft = details.get("draft") or {}
            if asks > MAX_ADDRESS_ASKS:
                await self._to_human("not_understood")
            elif any(draft.values()):
                missing = _missing_part(draft)
                await self._ask(missing, self._say(f"ask_{missing}"))
            else:
                key = "ask_address_first" if day or slot or wants_delivery else "ask_address"
                await self._ask("address", self._say(key))
        elif day:
            named = date_name(date.fromisoformat(day), self._chat.language)
            await self._ask("slot", self._say("ask_time", date=named))
        elif slot:
            example = calendar.nearest_bookable(
                calendar.today(self._now) + timedelta(days=1), slot, self._now
            )
            language = self._chat.language
            await self._ask(
                "slot",
                self._say(
                    "ask_day", slot=slot_name(slot, language), date=date_name(example, language)
                ),
            )
        else:
            await self._ask("slot", self._say("ask_slot"))

    async def _collect_address(self, parts: AddressParts) -> bool:
        """Add new parts and check them. True when the address is complete."""
        details = dict(self._chat.details)
        draft = dict(details.get("draft") or details.get("address") or {})
        if parts.line1:
            draft["line1"] = parts.line1
        if parts.landmark:
            draft["landmark"] = parts.landmark
        if parts.pincode:
            problem = await self._pincode_problem(parts.pincode)
            await self._record("pincode_checked", problem=problem)
            if problem == "unavailable":
                await self._to_human("pincode_check_failed")
                return False
            if problem:
                draft.pop("pincode", None)
                details["bad_pincodes"] = details.get("bad_pincodes", 0) + 1
                details["draft"] = draft
                details.pop("address", None)
                self._chat.details = details
                await self._replace_open_proposal()
                if details["bad_pincodes"] >= MAX_BAD_PINCODES:
                    await self._to_human("pincode")
                else:
                    await self._ask("pincode", self._say(problem, pincode=parts.pincode))
                return False
            draft["pincode"] = parts.pincode

        details["draft"] = draft
        self._chat.details = details
        if missing := _missing_part(draft):
            nothing_yet = not any(draft.values())
            await self._replace_open_proposal()
            await self._ask(
                "address" if nothing_yet else missing,
                self._say("ask_address" if nothing_yet else f"ask_{missing}"),
            )
            return False

        address = {k: draft[k] for k in ("line1", "landmark", "pincode")}
        # The TMS does not check the city, so take it from the pincode where we can.
        city = city_for(address["pincode"])
        if not city and address["pincode"][:3] == str(self._ndr.address.get("pincode", ""))[:3]:
            city = self._ndr.address.get("city")
        if city:
            address["city"] = city
            address["line1"] = without_city(address["line1"], city)
        details["address"] = address
        details.pop("draft", None)
        self._chat.details = details
        return True

    async def _pincode_problem(self, pincode: str) -> str | None:
        try:
            result = await self._client.check_pincode(pincode)
        except TmsUnavailable:
            return "unavailable"
        except TmsRejected:
            return "bad_pincode"
        if not result["valid"]:
            return "bad_pincode"
        return None if result["serviceable"] else "unserviceable"

    def _return_reason(self) -> str:
        return f"Customer confirmed return on chat ({self._ndr.reason_code})"

    # Proposing and confirming

    async def _open_proposal(self) -> Proposal | None:
        return await self._session.scalar(
            select(Proposal).where(
                Proposal.conversation_id == self._chat.id, Proposal.status == "open"
            )
        )

    async def _replace_open_proposal(self) -> None:
        await self._session.execute(
            update(Proposal)
            .where(Proposal.conversation_id == self._chat.id, Proposal.status == "open")
            .values(status="replaced")
        )

    async def _allowed(self, actions: list[dict[str, Any]]) -> bool:
        """The brand's limits. A person takes over what the agent may not do."""
        for action in actions:
            if action["action"] not in self._rules.actions:
                await self._to_human(f"not_allowed_{action['action']}")
                return False
        return True

    async def _propose(self, actions: list[dict[str, Any]]) -> None:
        if not await self._allowed(actions):
            return
        await self._replace_open_proposal()
        proposal = Proposal(conversation_id=self._chat.id, actions=actions, status="open")
        self._session.add(proposal)
        await self._session.flush()
        await self._record("proposed", proposal_id=proposal.id)
        self._chat.state = "confirming"
        self._chat.question = "confirm"
        await self.send(self._describe(actions))

    def _describe(self, actions: list[dict[str, Any]]) -> str:
        parts = []
        for action in actions:
            payload, name = action["payload"], action["action"]
            values: dict[str, Any] = {}
            if name == "reattempt":
                values = self._slot_values(payload)
            elif name == "payment-mode":
                values = {"amount": self._ndr.cod_amount}
            elif name == "address":
                values = {"address": _address_text(payload)}
            parts.append(self._say(f"part_{name}", **values))
        return " ".join([*parts, self._say("confirm_question")])

    def _slot_values(self, payload: dict[str, Any]) -> dict[str, str]:
        language = self._chat.language
        return {
            "date": date_name(date.fromisoformat(payload["date"]), language),
            "slot": slot_name(payload["slot"], language),
        }

    async def _confirm(self, proposal: Proposal) -> None:
        if not await self._allowed(proposal.actions):  # changed since we asked
            return
        for action in proposal.actions:
            payload = action["payload"]
            if action["action"] == "reattempt" and not calendar.is_bookable(
                date.fromisoformat(payload["date"]), payload["slot"], self._now
            ):
                # They answered so late that the slot has passed. Offer the next one.
                message = Message(day=date.fromisoformat(payload["date"]), slot=payload["slot"])
                self._chat.details = {**self._chat.details, **self._choose_day(message)}
                await self._next_step()
                return
        proposal.status = "confirmed"
        proposal.confirmed_at = self._now
        self._chat.state = "writing"
        self.confirmed_proposal = proposal.id
        await self._record("confirmed", proposal_id=proposal.id, message_id=self._message_id)

    async def _yes_without_proposal(self) -> None:
        """ "Yes" to an open question: move forward instead of guessing."""
        if self._chat.question in ("refused", "payment"):
            await self._ask(self._chat.question, self._question_text())
        else:
            await self._next_step(wants_delivery=True)

    async def _no(self, proposal: Proposal | None) -> None:
        if proposal is None:
            # "No" to "which day suits you?" may mean they do not want the parcel.
            if not await self._allowed([{"action": "rto"}]):
                return
            await self._ask("refused", self._say("ask_refused"))
            return
        await self._replace_open_proposal()
        self._chat.state = "collecting"
        if any(a["action"] == "rto" for a in proposal.actions):
            await self._next_step(wants_delivery=True)
            return
        # Forget the refused details, so a later yes cannot bring them back.
        self._chat.details = {
            k: v for k, v in self._chat.details.items() if k in ("address_ok", "bad_pincodes")
        }
        await self._ask("change", self._say("ask_change"))

    # Asking again

    async def _ask(self, question: str, text: str) -> None:
        self._chat.state = "collecting"
        self._chat.question = question
        await self.send(text)

    def _question_text(self) -> str:
        key = f"ask_{self._chat.question}"
        details = self._chat.details
        if self._chat.question == "slot" and details.get("day"):
            named = date_name(date.fromisoformat(details["day"]), self._chat.language)
            return self._say("ask_time", date=named)
        return self._say("ask_slot" if self._chat.question == "confirm" else key)

    async def _repeat_question(self, proposal: Proposal | None) -> None:
        await self.send(self._describe(proposal.actions) if proposal else self._question_text())

    async def _not_understood(self, proposal: Proposal | None) -> None:
        self._chat.unclear_count += 1
        if self._chat.unclear_count > MAX_UNCLEAR:
            await self._to_human("not_understood")
            return
        self._notes.append(self._say("unclear"))
        await self._repeat_question(proposal)

    async def _refuse_discount(self, proposal: Proposal | None) -> None:
        self._notes.append(self._say("no_promise"))
        if proposal or "rto" not in self._rules.actions:
            await self._repeat_question(proposal)
        else:
            await self._ask("refused", self._say("ask_refused"))

    # Endings

    async def _to_human(self, reason: str, *, tell: bool = True) -> None:
        await self._replace_open_proposal()
        self._chat.state = "needs_human"
        self._chat.handoff_reason = reason
        self._chat.nudge_at = None
        await self._record("handed_over", reason=reason)
        if tell:
            await self.send(self._say("handoff"))

    async def _close_politely(self) -> None:
        await self._replace_open_proposal()
        self._chat.state = "closed"
        self._chat.outcome = self._chat.outcome or "close_politely"
        await self.send(self._say("close_politely"))
        await self._record("closed")

    async def _opt_out(self) -> None:
        """Say goodbye once, then block every later message."""
        await self._replace_open_proposal()
        chat, ndr = self._chat, self._ndr
        chat.state = "opted_out"
        chat.outcome = chat.outcome or "opt_out"
        await self._record("opted_out")
        await self.send(self._say("opted_out"))
        chat.nudge_at = None
        await self._session.execute(
            insert(OptOut)
            .values(
                tenant_id=ndr.tenant_id,
                phone_fingerprint=fingerprint(ndr.customer_phone),
                ndr_pk=ndr.id,
                blocks_phone=chat.source == "outreach",
            )
            .on_conflict_do_nothing()
        )
        write = await plan_write(self._session, ndr, "opt-out", {}, request_id=f"opt-out:{ndr.id}")
        self.opted_out_write = write.id

    async def _after_end(self, message: Message, parts: AddressParts) -> None:
        """A message after the conversation finished."""
        chat = self._chat
        wants_change = bool(
            parts or message.day or message.slot or message.too_late or message.pay_online
            or message.wants_return or message.wants_delivery or message.wants_address
        )  # fmt: skip
        if message.human:
            await self._to_human("customer_asked")
        elif chat.state == "closed":
            if wants_change:  # they calmed down and want help after all
                chat.state = "collecting"
                chat.outcome = None
                await self._decide(message, parts)
        elif message.abuse and not wants_change:
            return
        elif message.discount and not wants_change:
            await self.send(self._say("no_promise"))
        elif message.yes or message.no or message.greeting or message.off_topic:
            await self.send(self._say("thanks"))
        elif wants_change and await self._is_already_booked(message, parts):
            booked = {"date": chat.details["booked_day"], "slot": chat.details["booked_slot"]}
            await self.send(self._say("already_booked", **self._slot_values(booked)))
        elif message.tokens and set(message.tokens) & {"thanks", "thank", "धन्यवाद", "நன்றி"}:
            await self.send(self._say("thanks"))
        else:
            # The TMS records a second booking, so a person makes this change.
            await self._to_human("change_after_booking" if wants_change else "after_booking")

    async def _is_already_booked(self, message: Message, parts: AddressParts) -> bool:
        details = self._chat.details
        if "booked_day" not in details or parts or message.wants_return or message.pay_online:
            return False
        same_day = message.day is None or message.day.isoformat() == details["booked_day"]
        same_slot = message.slot in (None, details["booked_slot"])
        return same_day and same_slot and not message.too_late

    async def report(self, done: list[TmsWrite], failed: TmsWrite | None, conflict: bool) -> None:
        """Tell the customer what the TMS accepted, then ask for what is still missing."""
        chat = self._chat
        details = dict(chat.details)
        for write in done:
            values: dict[str, Any] = {}
            if write.action == "reattempt":
                values = self._slot_values(write.payload)
                details |= {
                    "booked_day": write.payload["date"],
                    "booked_slot": write.payload["slot"],
                }
            elif write.action == "payment-mode":
                values = {"link": (write.response or {}).get("payment_link") or ""}
                details["prepaid_done"] = True
            elif write.action == "address":
                details.pop("address", None)
                details["address_ok"] = True
            self._notes.append(self._say(f"done_{write.action}", **values))
            chat.outcome = OUTCOMES[write.action]
            chat.resolved_at = chat.resolved_at or self._now
        chat.details = details
        if chat.state != "writing":
            # They opted out or went to a person while the TMS was slow.
            await self.send()
            return
        if conflict or failed:
            code = failed.error_code if failed else "CONFLICT"
            log.warning("Conversation %s needs a person: %s", chat.id, code)
            await self._to_human(f"tms_{code}".lower())
        elif any(w.action in ("reattempt", "rto") for w in done):
            chat.state = "resolved"
            await self.send()
            await self._record("resolved", outcome=chat.outcome)
        else:
            # An address or payment change leaves the parcel without a delivery slot.
            chat.state = "collecting"
            await self._next_step()


def _first_question(reason_code: str, rules: BrandRules) -> str:
    question = FIRST_QUESTION.get(reason_code, "slot")
    needs = {"refused": "rto", "payment": "payment-mode"}.get(question)
    return question if needs is None or needs in rules.actions else "slot"


def _missing_part(draft: dict[str, str]) -> str | None:
    if len(draft.get("line1", "")) < MIN_LINE1:
        return "line1"
    return next((f for f in ("landmark", "pincode") if not draft.get(f)), None)


def _address_text(address: dict[str, str]) -> str:
    parts = [address["line1"], address["landmark"], address.get("city", "")]
    return ", ".join(p for p in parts if p) + f" - {address['pincode']}"
