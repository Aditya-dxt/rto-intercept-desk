"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-22 18:10:00
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB_VARIANT = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "shipments",
        sa.Column("tenant_key_hash", sa.String(length=64), nullable=False),
        sa.Column("awb", sa.String(length=64), nullable=False),
        sa.Column("tenant_key_enc", sa.Text(), nullable=False),
        sa.Column("ndr_id", sa.String(length=64), nullable=False),
        sa.Column("brand", sa.String(length=120), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("courier_remark", sa.Text(), nullable=False),
        sa.Column("cod_amount", sa.Integer(), nullable=False),
        sa.Column("customer_name", sa.String(length=120), nullable=False),
        sa.Column("phone_enc", sa.Text(), nullable=False),
        sa.Column("phone_masked", sa.String(length=32), nullable=False),
        sa.Column("preferred_language", sa.String(length=16), nullable=True),
        sa.Column("address_json", JSONB_VARIANT, nullable=False),
        sa.Column("items_json", JSONB_VARIANT, nullable=False),
        sa.Column("ndr_attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=True),
        sa.Column("opted_out", sa.Boolean(), nullable=False),
        sa.Column("escalated", sa.Boolean(), nullable=False),
        sa.Column("taken_over_by", sa.String(length=64), nullable=True),
        sa.Column("is_seeded", sa.Boolean(), nullable=False),
        sa.Column("first_contact_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_key_hash", "awb"),
        sa.UniqueConstraint("tenant_key_hash", "ndr_id", name="uq_shipments_tenant_ndr"),
    )
    op.create_index("ix_shipments_brand", "shipments", ["brand"])
    op.create_index("ix_shipments_status", "shipments", ["status"])

    op.create_table(
        "conversations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_key_hash", sa.String(length=64), nullable=False),
        sa.Column("awb", sa.String(length=64), nullable=False),
        sa.Column("language_detected", sa.String(length=16), nullable=True),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("state_data", JSONB_VARIANT, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_key_hash", "awb"],
            ["shipments.tenant_key_hash", "shipments.awb"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_conversations_shipment", "conversations", ["tenant_key_hash", "awb"]
    )

    op.create_table(
        "messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=False),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("lang", sa.String(length=16), nullable=True),
        sa.Column("llm_usage", JSONB_VARIANT, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_messages_conv_created", "messages", ["conversation_id", "created_at"])

    op.create_table(
        "timeline_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_key_hash", sa.String(length=64), nullable=False),
        sa.Column("awb", sa.String(length=64), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("type", sa.String(length=40), nullable=False),
        sa.Column("actor", sa.String(length=24), nullable=False),
        sa.Column("payload", JSONB_VARIANT, nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_key_hash", "awb"],
            ["shipments.tenant_key_hash", "shipments.awb"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_timeline_shipment_ts", "timeline_events", ["tenant_key_hash", "awb", "ts"]
    )

    op.create_table(
        "tms_outbox",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_key_hash", sa.String(length=64), nullable=False),
        sa.Column("awb", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("canonical_params", JSONB_VARIANT, nullable=False),
        sa.Column("idempotency_key", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("response_body", JSONB_VARIANT, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_key_hash", "awb"],
            ["shipments.tenant_key_hash", "shipments.awb"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_outbox_status_created", "tms_outbox", ["status", "created_at"])

    op.create_table(
        "brand_config",
        sa.Column("brand", sa.String(length=120), nullable=False),
        sa.Column("tone", sa.String(length=32), nullable=False),
        sa.Column("allow_prepaid", sa.Boolean(), nullable=False),
        sa.Column("allow_address_update", sa.Boolean(), nullable=False),
        sa.Column("languages", JSONB_VARIANT, nullable=False),
        sa.Column("sender_name", sa.String(length=120), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("brand"),
    )

    op.create_table(
        "poll_state",
        sa.Column("tenant_key_hash", sa.String(length=64), nullable=False),
        sa.Column("last_full_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_page", sa.Integer(), nullable=False),
        sa.Column("counters", JSONB_VARIANT, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_key_hash"),
    )


def downgrade() -> None:
    op.drop_table("poll_state")
    op.drop_table("brand_config")
    op.drop_index("ix_outbox_status_created", table_name="tms_outbox")
    op.drop_table("tms_outbox")
    op.drop_index("ix_timeline_shipment_ts", table_name="timeline_events")
    op.drop_table("timeline_events")
    op.drop_index("ix_messages_conv_created", table_name="messages")
    op.drop_table("messages")
    op.drop_index("ix_conversations_shipment", table_name="conversations")
    op.drop_table("conversations")
    op.drop_index("ix_shipments_status", table_name="shipments")
    op.drop_index("ix_shipments_brand", table_name="shipments")
    op.drop_table("shipments")
