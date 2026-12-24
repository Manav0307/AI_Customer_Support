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


class Ndr(Base):
    """A failed delivery, as the TMS reported it."""

    __tablename__ = "ndrs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "ndr_id"),
        Index("ix_ndrs_tenant_awb", "tenant_id", "awb"),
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

    tenant: Mapped[Tenant] = relationship()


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
            postgresql_where=text("action <> 'address' AND status <> 'rejected'"),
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

    status: Mapped[str] = mapped_column(default="pending")  # pending, succeeded, rejected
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
