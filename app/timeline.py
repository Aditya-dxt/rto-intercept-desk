from __future__ import annotations

from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock, default_clock
from app.db.models import TimelineEvent
from app.security import mask


class TimelineActor(StrEnum):
    SYSTEM = "system"
    LLM = "llm"
    CUSTOMER = "customer"
    OPS = "ops"
    TMS = "tms"


class TimelineType(StrEnum):
    NDR_INGESTED = "ndr_ingested"
    OPENER_SENT = "opener_sent"
    CUSTOMER_MESSAGE = "customer_message"
    REMINDER_SENT = "reminder_sent"
    PINCODE_CHECKED = "pincode_checked"
    LLM_PARSE = "llm_parse"
    VALIDATION_FAILED = "validation_failed"
    ACTION_DECIDED = "action_decided"
    WRITE_PROPOSED = "write_proposed"
    WRITE_ATTEMPT = "write_attempt"
    WRITE_RETRY = "write_retry"
    WRITE_SUCCESS = "write_success"
    WRITE_FAILED = "write_failed"
    TAKEOVER_STARTED = "takeover_started"
    TAKEOVER_ENDED = "takeover_ended"
    ESCALATED = "escalated"
    OPTED_OUT = "opted_out"
    GUARDRAIL_BLOCKED = "guardrail_blocked"
    VOICE_CALL = "voice_call"


async def record_timeline_event(
    session: AsyncSession,
    *,
    tenant_key_hash: str,
    awb: str,
    event_type: TimelineType | str,
    actor: TimelineActor | str,
    payload: dict[str, Any] | None = None,
    correlation_id: str | None = None,
    clock: Clock = default_clock,
) -> TimelineEvent:
    """Single append-only writer for timeline events; masks PII before persistence."""
    masked_payload = mask(payload or {})
    row = TimelineEvent(
        tenant_key_hash=tenant_key_hash,
        awb=awb,
        ts=clock.now_ist(),
        type=str(event_type),
        actor=str(actor),
        payload=masked_payload,
        correlation_id=correlation_id,
    )
    session.add(row)
    await session.flush()
    return row


async def list_timeline_events(
    session: AsyncSession,
    *,
    tenant_key_hash: str,
    awb: str,
) -> list[TimelineEvent]:
    stmt = (
        select(TimelineEvent)
        .where(
            TimelineEvent.tenant_key_hash == tenant_key_hash,
            TimelineEvent.awb == awb,
        )
        .order_by(TimelineEvent.ts.asc(), TimelineEvent.id.asc())
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())
