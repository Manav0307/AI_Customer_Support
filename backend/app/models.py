from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Tenant(Base):
    """One TMS API key. Test tenants see copies of the same data, so we keep them apart."""

    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(primary_key=True)
    key_fingerprint: Mapped[str] = mapped_column(unique=True)
    api_key_encrypted: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # A fingerprint of the webhook address the TMS accepted, so we register each one once
    webhook_mark: Mapped[str | None]
    webhook_registered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Ndr(Base):
    """A failed delivery, as the TMS reported it."""

    __tablename__ = "ndrs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "ndr_id"),
        Index("ix_ndrs_tenant_awb", "tenant_id", "awb"),
        Index("ix_ndrs_attempted_at", "attempted_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    ndr_id: Mapped[str]
    awb: Mapped[str]
    brand: Mapped[str]
    reason_code: Mapped[str]
    courier_remark: Mapped[str]
    attempt_no: Mapped[int]
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payment_mode: Mapped[str]
    cod_amount: Mapped[int]
    customer_name: Mapped[str]
    customer_phone: Mapped[str]
    preferred_language: Mapped[str | None]
    address: Mapped[dict[str, Any]] = mapped_column(JSONB)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # poll, webhook, or request (asked for directly by a demo or a test)
    found_by: Mapped[str] = mapped_column(server_default="poll")

    tenant: Mapped[Tenant] = relationship(lazy="joined", innerjoin=True)


class WebhookEvent(Base):
    """A signal from the TMS, saved before we answer it. Holds no customer details."""

    __tablename__ = "webhook_events"
    __table_args__ = (
        Index(
            "uq_webhook_events_one_waiting",
            "awb",
            unique=True,
            postgresql_where=text("status = 'waiting'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    awb: Mapped[str]  # empty if we found no shipment number in the event
    status: Mapped[str] = mapped_column(default="waiting")  # waiting, done, gave_up
    signals: Mapped[int] = mapped_column(default=1)  # repeats received while waiting
    attempts: Mapped[int] = mapped_column(default=0)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BrandSettings(Base):
    """How the agent speaks and what it may do for one brand. No row means the defaults."""

    __tablename__ = "brand_settings"

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), primary_key=True)
    brand: Mapped[str] = mapped_column(primary_key=True)
    tone: Mapped[str]
    languages: Mapped[list[str]] = mapped_column(JSONB)
    actions: Mapped[list[str]] = mapped_column(JSONB)
    updated_by: Mapped[str]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TmsWrite(Base):
    """A change we intend to make in the TMS, saved before we send it."""

    __tablename__ = "tms_writes"
    __table_args__ = (
        # The rule against double booking. A rejected write changed nothing, so it may
        # be tried again. Addresses can be corrected more than once.
        Index(
            "uq_tms_writes_one_per_ndr",
            "ndr_pk",
            "action",
            unique=True,
            postgresql_where=text("action <> 'address' AND status NOT IN ('rejected', 'replaced')"),
        ),
        Index("ix_tms_writes_due", "next_attempt_at", postgresql_where=text("status = 'pending'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ndr_pk: Mapped[int] = mapped_column(ForeignKey("ndrs.id"))
    action: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Set by the caller, so asking twice for the same thing creates one write.
    request_id: Mapped[str] = mapped_column(unique=True)
    # Sent to the TMS. Never changes, so every retry is safe.
    idempotency_key: Mapped[str] = mapped_column(unique=True)

    # The booking that a team member knowingly changes or adds to with this write.
    after_id: Mapped[int | None] = mapped_column(ForeignKey("tms_writes.id"))

    # pending, succeeded, rejected, replaced (by a later booking)
    status: Mapped[str] = mapped_column(default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Until this time one worker owns the write. If it crashes, another takes over.
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None]
    response: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    ndr: Mapped[Ndr] = relationship()


class Conversation(Base):
    """One chat about one failed delivery."""

    __tablename__ = "conversations"
    __table_args__ = (
        Index(
            "ix_conversations_nudge",
            "nudge_at",
            postgresql_where=text("nudge_at IS NOT NULL"),
        ),
    )

    # A random id, because eval clients use it in URLs.
    id: Mapped[str] = mapped_column(primary_key=True)
    ndr_pk: Mapped[int] = mapped_column(ForeignKey("ndrs.id"), unique=True)
    source: Mapped[str]  # outreach, eval, demo
    language: Mapped[str]
    # collecting, confirming, writing, resolved, closed, needs_human, human_active, opted_out
    state: Mapped[str] = mapped_column(default="collecting")
    question: Mapped[str] = mapped_column(default="slot")  # what we asked last
    # Address parts, day and slot collected so far
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    unclear_count: Mapped[int] = mapped_column(default=0)
    outcome: Mapped[str | None]  # reattempt, address_update, prepaid, rto, opt_out, ...
    handoff_reason: Mapped[str | None]
    owner: Mapped[str | None]  # the team member who has taken over
    reminded: Mapped[bool] = mapped_column(default=False)
    # When to remind the customer, or hand over if we already did
    nudge_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    ndr: Mapped[Ndr] = relationship(lazy="joined", innerjoin=True)


class ChatMessage(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation", "conversation_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"))
    sender: Mapped[str]  # customer, agent, human
    text: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Proposal(Base):
    """Exactly what we asked the customer to confirm."""

    __tablename__ = "proposals"
    __table_args__ = (
        Index(
            "uq_proposals_one_open",
            "conversation_id",
            unique=True,
            postgresql_where=text("status IN ('open', 'confirmed')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"))
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(default="open")  # open, replaced, confirmed, done
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OptOut(Base):
    """A customer who must not be messaged again. The phone is stored as a fingerprint."""

    __tablename__ = "opt_outs"
    __table_args__ = (UniqueConstraint("ndr_pk"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    phone_fingerprint: Mapped[str] = mapped_column(index=True)
    ndr_pk: Mapped[int] = mapped_column(ForeignKey("ndrs.id"))
    # Fresh sandbox shipments all share one phone. Only real outreach blocks the phone;
    # eval and demo chats block their own shipment.
    blocks_phone: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Event(Base):
    """One step in a shipment's history. The database refuses changes and deletes."""

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_ndr", "ndr_pk", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ndr_pk: Mapped[int] = mapped_column(ForeignKey("ndrs.id"))
    kind: Mapped[str]
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # The real time of the step, not the start of its transaction
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class AiCall(Base):
    """One AI request, for cost and quality reports. Holds no message text."""

    __tablename__ = "ai_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    model: Mapped[str]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    milliseconds: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
