from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JSONB_VARIANT = JSON().with_variant(JSONB, "postgresql")


class Base(DeclarativeBase):
    pass


class Shipment(Base):
    __tablename__ = "shipments"
    __table_args__ = (
        UniqueConstraint("tenant_key_hash", "ndr_id", name="uq_shipments_tenant_ndr"),
        Index("ix_shipments_status", "status"),
        Index("ix_shipments_brand", "brand"),
    )

    tenant_key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    awb: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_key_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ndr_id: Mapped[str] = mapped_column(String(64), nullable=False)
    brand: Mapped[str] = mapped_column(String(120), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    courier_remark: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cod_amount: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    phone_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")
    phone_masked: Mapped[str] = mapped_column(String(32), nullable=False, default="****")
    preferred_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    address_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB_VARIANT, nullable=False, default=dict
    )
    items_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB_VARIANT, nullable=False, default=list
    )
    ndr_attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    opted_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    escalated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    taken_over_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_seeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    first_contact_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_key_hash", "awb"],
            ["shipments.tenant_key_hash", "shipments.awb"],
            ondelete="CASCADE",
        ),
        Index("ix_conversations_shipment", "tenant_key_hash", "awb"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    awb: Mapped[str] = mapped_column(String(64), nullable=False)
    language_detected: Mapped[str | None] = mapped_column(String(16), nullable=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="opened")
    state_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB_VARIANT, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        Index("ix_messages_conv_created", "conversation_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)  # in | out | ops
    text: Mapped[str] = mapped_column(Text, nullable=False)
    lang: Mapped[str | None] = mapped_column(String(16), nullable=True)
    llm_usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB_VARIANT, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TimelineEvent(Base):
    __tablename__ = "timeline_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_key_hash", "awb"],
            ["shipments.tenant_key_hash", "shipments.awb"],
            ondelete="CASCADE",
        ),
        Index("ix_timeline_shipment_ts", "tenant_key_hash", "awb", "ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    awb: Mapped[str] = mapped_column(String(64), nullable=False)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    actor: Mapped[str] = mapped_column(String(24), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB_VARIANT, nullable=False, default=dict)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class TMSOutbox(Base):
    __tablename__ = "tms_outbox"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_key_hash", "awb"],
            ["shipments.tenant_key_hash", "shipments.awb"],
            ondelete="CASCADE",
        ),
        Index("ix_outbox_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    awb: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    canonical_params: Mapped[dict[str, Any]] = mapped_column(
        JSONB_VARIANT, nullable=False, default=dict
    )
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSONB_VARIANT, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BrandConfig(Base):
    __tablename__ = "brand_config"

    brand: Mapped[str] = mapped_column(String(120), primary_key=True)
    tone: Mapped[str] = mapped_column(String(32), nullable=False, default="casual")
    allow_prepaid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    allow_address_update: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    languages: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT, nullable=False, default=lambda: ["en", "hinglish", "hi", "ta"]
    )
    sender_name: Mapped[str] = mapped_column(
        String(120), nullable=False, default="Dellivery Support"
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PollState(Base):
    __tablename__ = "poll_state"

    tenant_key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_full_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_page: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    counters: Mapped[dict[str, Any]] = mapped_column(JSONB_VARIANT, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
