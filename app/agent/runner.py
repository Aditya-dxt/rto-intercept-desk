from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.cost import compute_llm_cost_inr
from app.agent.llm.base import LLMClient
from app.agent.machine import evaluate_turn
from app.agent.nlu import parse_customer_message
from app.agent.replies import build_opener_message, compose_safe_reply, render_template
from app.agent.states import TERMINAL_STATES, ConvState
from app.clock import Clock, default_clock
from app.db.models import BrandConfig, Conversation, Message, Shipment
from app.security import FieldCipher
from app.timeline import TimelineActor, TimelineType, record_timeline_event
from app.tms.client import TMSClient
from app.tms.ingest import ensure_brand_config, ingest_ndr_event, tenant_hash
from app.tms.outbox import ShipmentLockRegistry, execute_tms_write


class ShipmentNotFoundError(LookupError):
    pass


class ConversationNotFoundError(LookupError):
    pass


# Reviewed templates whose exact facts (pincode, Sunday, dates/slots, confirmations, safety copy)
# must never be paraphrased away by an LLM rewrite.
_DETERMINISTIC_REPLY_KEYS = frozenset(
    {
        "reject_pincode",
        "reject_sunday",
        "reject_out_of_window",
        "reject_past_slot",
        "confirm_reattempt",
        "confirm_address",
        "confirm_prepaid",
        "confirm_rto",
        "done_reattempt",
        "done_address",
        "done_prepaid",
        "done_rto",
        "no_promise",
        "opt_out_confirmed",
        "close_politely",
        "brand_action_disabled",
        "terminal_ack",
    }
)


async def start_conversation(
    session_maker: async_sessionmaker[AsyncSession],
    tms_client: TMSClient,
    *,
    api_key: str,
    awb: str,
    cipher: FieldCipher,
    clock: Clock = default_clock,
    source: str = "eval",
) -> tuple[Conversation, list[str]]:
    """Idempotently open a conversation for an AWB using the caller's TMS key."""
    t_hash = tenant_hash(api_key)

    async with session_maker() as session:
        shipment = await session.get(Shipment, (t_hash, awb))

    if shipment is None:
        resp = await tms_client.get_ndr_by_awb(api_key, awb)
        items = resp.get("data") or resp.get("items") or []
        if not items:
            raise ShipmentNotFoundError(f"AWB {awb} not found in TMS")
        async with session_maker() as session:
            shipment, _ = await ingest_ndr_event(
                session,
                api_key=api_key,
                raw_ndr=items[0],
                cipher=cipher,
                clock=clock,
                source=source,
            )
            await session.commit()

    async with session_maker() as session:
        shipment = await session.get(Shipment, (t_hash, awb))
        assert shipment is not None

        if shipment.opted_out:
            existing_res = await session.execute(
                select(Conversation)
                .where(Conversation.tenant_key_hash == t_hash, Conversation.awb == awb)
                .order_by(Conversation.created_at.desc())
            )
            existing = existing_res.scalars().first()
            if existing is None:
                existing = Conversation(
                    id=str(uuid.uuid4()),
                    tenant_key_hash=t_hash,
                    awb=awb,
                    language_detected=shipment.preferred_language or "en",
                    state=ConvState.OPTED_OUT.value,
                    state_data={"turn_count": 0, "reminder_sent": False},
                    created_at=clock.now_ist(),
                    closed_at=clock.now_ist(),
                )
                session.add(existing)
                await session.commit()
            return existing, []

        # Return existing open conversation instead of duplicating state on repeated calls.
        existing_res = await session.execute(
            select(Conversation)
            .where(
                Conversation.tenant_key_hash == t_hash,
                Conversation.awb == awb,
            )
            .order_by(Conversation.created_at.desc())
        )
        for existing in existing_res.scalars().all():
            if ConvState(existing.state) not in TERMINAL_STATES:
                msgs_res = await session.execute(
                    select(Message)
                    .where(Message.conversation_id == existing.id, Message.direction == "out")
                    .order_by(Message.created_at.asc(), Message.id.asc())
                )
                out_msgs = [m.text for m in msgs_res.scalars().all()]
                return existing, out_msgs[:1] if out_msgs else []

        brand_cfg = await ensure_brand_config(session, shipment.brand, clock=clock)
        opener_text, opener_lang = build_opener_message(
            reason_code=shipment.reason_code,
            brand=shipment.brand,
            items=list(shipment.items_json or []),
            cod_amount=shipment.cod_amount,
            attempt_no=shipment.attempt_no,
            preferred_language=shipment.preferred_language,
            tone=brand_cfg.tone,
        )
        now = clock.now_ist()
        conv = Conversation(
            id=str(uuid.uuid4()),
            tenant_key_hash=t_hash,
            awb=awb,
            language_detected=shipment.preferred_language or opener_lang,
            state=ConvState.OPENED.value,
            state_data={"turn_count": 0, "reminder_sent": False},
            created_at=now,
        )
        session.add(conv)
        session.add(
            Message(
                conversation_id=conv.id,
                direction="out",
                text=opener_text,
                lang=opener_lang,
                created_at=now,
            )
        )
        if shipment.first_contact_at is None:
            shipment.first_contact_at = now
        shipment.updated_at = now
        await record_timeline_event(
            session,
            tenant_key_hash=t_hash,
            awb=awb,
            event_type=TimelineType.OPENER_SENT,
            actor=TimelineActor.SYSTEM,
            payload={"conversation_id": conv.id, "lang": opener_lang},
            correlation_id=conv.id,
            clock=clock,
        )
        await session.commit()
        return conv, [opener_text]


async def process_customer_message(
    session_maker: async_sessionmaker[AsyncSession],
    tms_client: TMSClient,
    *,
    conversation_id: str,
    text: str,
    cipher: FieldCipher,
    locks: ShipmentLockRegistry,
    llm_client: LLMClient | None = None,
    clock: Clock = default_clock,
    require_confirmation: bool = False,
    shadow_mode: bool = False,
    fallback_api_key: str = "",
) -> list[str]:
    """Run one synchronous customer turn through NLU, validators, state machine, and outbox."""
    async with session_maker() as session:
        conv = await session.get(Conversation, conversation_id)
        if conv is None:
            raise ConversationNotFoundError(f"Conversation {conversation_id} not found")
        shipment = await session.get(Shipment, (conv.tenant_key_hash, conv.awb))
        if shipment is None:
            raise ShipmentNotFoundError(f"Shipment {conv.awb} not found")
        brand_cfg = await session.get(BrandConfig, shipment.brand)

        now = clock.now_ist()
        session.add(
            Message(
                conversation_id=conv.id,
                direction="in",
                text=text,
                lang=conv.language_detected,
                created_at=now,
            )
        )
        await record_timeline_event(
            session,
            tenant_key_hash=conv.tenant_key_hash,
            awb=conv.awb,
            event_type=TimelineType.CUSTOMER_MESSAGE,
            actor=TimelineActor.CUSTOMER,
            payload={"conversation_id": conv.id, "text": text},
            correlation_id=conv.id,
            clock=clock,
        )

        # Opted-out or human-taken-over shipments never run automated replies.
        if shipment.opted_out or ConvState(conv.state) == ConvState.OPTED_OUT:
            await session.commit()
            return []
        if shipment.taken_over_by:
            await session.commit()
            return []

        api_key = cipher.decrypt(shipment.tenant_key_enc) or fallback_api_key
        t_hash = conv.tenant_key_hash
        awb = conv.awb
        cur_state = conv.state
        state_data = dict(conv.state_data or {})
        preferred_lang = conv.language_detected or shipment.preferred_language
        reason_code = shipment.reason_code
        brand = shipment.brand
        city = str((shipment.address_json or {}).get("city") or "Mumbai")
        cod_amount = shipment.cod_amount
        allow_prepaid = brand_cfg.allow_prepaid if brand_cfg is not None else True
        allow_address = brand_cfg.allow_address_update if brand_cfg is not None else True
        await session.commit()

    # Run NLU & live pincode serviceability outside the DB write lock.
    nlu = await parse_customer_message(
        text,
        reason_code=reason_code,
        current_state=cur_state,
        preferred_language=preferred_lang,
        llm_client=llm_client,
        clock=clock,
        existing_date_iso=state_data.get("date"),
    )

    pincode_serviceable: bool | None = None
    pin_check_payload: dict[str, Any] | None = None
    candidate_pin = nlu.pincode or state_data.get("pincode")
    if (
        not nlu.opt_out
        and not nlu.abuse
        and candidate_pin
        and len(str(candidate_pin)) == 6
        and str(candidate_pin).isdigit()
        and api_key
    ):
        pin_resp = await tms_client.check_pincode(api_key, str(candidate_pin))
        pincode_serviceable = bool(pin_resp.get("serviceable", False))
        pin_check_payload = {"pincode": str(candidate_pin), "serviceable": pincode_serviceable}

    decision = evaluate_turn(
        current_state=cur_state,
        state_data=state_data,
        nlu=nlu,
        brand=brand,
        city=city,
        cod_amount=cod_amount,
        allow_prepaid=allow_prepaid,
        allow_address_update=allow_address,
        pincode_serviceable=pincode_serviceable,
        require_confirmation=require_confirmation,
        clock=clock,
    )

    # Record NLU + pincode timeline events before executing writes.
    async with session_maker() as session:
        await record_timeline_event(
            session,
            tenant_key_hash=t_hash,
            awb=awb,
            event_type=TimelineType.LLM_PARSE,
            actor=TimelineActor.LLM,
            payload={
                "intent": nlu.intent,
                "language": nlu.language,
                "confidence": nlu.confidence,
                "model": nlu.llm_model,
            },
            correlation_id=conversation_id,
            clock=clock,
        )
        if pin_check_payload is not None:
            await record_timeline_event(
                session,
                tenant_key_hash=t_hash,
                awb=awb,
                event_type=TimelineType.PINCODE_CHECKED,
                actor=TimelineActor.TMS,
                payload=pin_check_payload,
                correlation_id=conversation_id,
                clock=clock,
            )
        for ev_type, ev_payload in decision.timeline_notes:
            await record_timeline_event(
                session,
                tenant_key_hash=t_hash,
                awb=awb,
                event_type=ev_type,
                actor=TimelineActor.SYSTEM,
                payload=ev_payload,
                correlation_id=conversation_id,
                clock=clock,
            )
        await session.commit()

    # Execute TMS writes synchronously through the durable outbox.
    for w in decision.writes:
        if not api_key:
            continue
        await execute_tms_write(
            session_maker,
            tms_client,
            api_key=api_key,
            awb=awb,
            action=w.action,
            params=w.params,
            locks=locks,
            clock=clock,
            shadow_mode=shadow_mode,
            correlation_id=conversation_id,
        )

    # Persist updated conversation state, shipment status, and reply message.
    async with session_maker() as session:
        conv = await session.get(Conversation, conversation_id)
        shipment = await session.get(Shipment, (t_hash, awb))
        assert conv is not None and shipment is not None

        now = clock.now_ist()
        conv.state = decision.next_state.value
        conv.state_data = decision.state_data
        conv.language_detected = nlu.language
        if decision.next_state in TERMINAL_STATES and conv.closed_at is None:
            conv.closed_at = now

        if decision.opted_out:
            shipment.opted_out = True
            shipment.status = "opted_out"
            shipment.outcome = "opt_out"
            shipment.resolved_at = shipment.resolved_at or now
            await record_timeline_event(
                session,
                tenant_key_hash=t_hash,
                awb=awb,
                event_type=TimelineType.OPTED_OUT,
                actor=TimelineActor.SYSTEM,
                payload={"conversation_id": conversation_id},
                correlation_id=conversation_id,
                clock=clock,
            )
        elif decision.next_state == ConvState.CLOSED_ABUSE:
            shipment.status = "closed_abuse"
            shipment.outcome = "close_politely"
            shipment.resolved_at = shipment.resolved_at or now
        elif decision.outcome and shipment.outcome is None:
            shipment.outcome = decision.outcome
            shipment.status = "resolved"
            shipment.resolved_at = shipment.resolved_at or now
        shipment.updated_at = now

        replies: list[str] = []
        if decision.reply_text:
            reply_llm = None if decision.reply_key in _DETERMINISTIC_REPLY_KEYS else llm_client
            safe_res = await compose_safe_reply(
                reply_llm,
                instruction=f"Reply for state {decision.next_state.value} ({decision.reply_key})",
                language=nlu.language,
                brand=brand,
                tone="casual",
                fallback_text=decision.reply_text,
                masked_context={
                    "awb": awb,
                    "reason_code": reason_code,
                    "reply_key": decision.reply_key,
                },
            )
            if safe_res.guardrail_blocked:
                await record_timeline_event(
                    session,
                    tenant_key_hash=t_hash,
                    awb=awb,
                    event_type=TimelineType.GUARDRAIL_BLOCKED,
                    actor=TimelineActor.SYSTEM,
                    payload={"reason": safe_res.block_reason, "reply_key": decision.reply_key},
                    correlation_id=conversation_id,
                    clock=clock,
                )
            tot_in = nlu.llm_tokens_in + safe_res.tokens_in
            tot_out = nlu.llm_tokens_out + safe_res.tokens_out
            model_used = safe_res.model if safe_res.tokens_in else nlu.llm_model
            usage = {
                "tokens_in": tot_in,
                "tokens_out": tot_out,
                "model": model_used,
                "cost_inr": compute_llm_cost_inr(model_used, tot_in, tot_out),
            }
            session.add(
                Message(
                    conversation_id=conv.id,
                    direction="out",
                    text=safe_res.text,
                    lang=nlu.language,
                    llm_usage=usage,
                    created_at=now,
                )
            )
            replies.append(safe_res.text)
        await session.commit()
        return replies


async def trigger_no_reply_tick(
    session_maker: async_sessionmaker[AsyncSession],
    *,
    conversation_id: str,
    clock: Clock = default_clock,
) -> tuple[str | None, bool]:
    """Send at most one reminder; on the next tick escalate to ops."""
    async with session_maker() as session:
        conv = await session.get(Conversation, conversation_id)
        if conv is None:
            raise ConversationNotFoundError(f"Conversation {conversation_id} not found")
        shipment = await session.get(Shipment, (conv.tenant_key_hash, conv.awb))
        if shipment is None:
            raise ShipmentNotFoundError(f"Shipment {conv.awb} not found")
        if shipment.opted_out or shipment.taken_over_by:
            return None, False

        cur = ConvState(conv.state)
        if cur in TERMINAL_STATES:
            return None, False

        lang = conv.language_detected or shipment.preferred_language or "en"
        data = dict(conv.state_data or {})
        now = clock.now_ist()

        if not data.get("reminder_sent"):
            msg = render_template(
                lang, "reminder", brand=shipment.brand, cod_amount=shipment.cod_amount
            )
            data["reminder_sent"] = True
            conv.state = ConvState.REMINDER_SENT.value
            conv.state_data = data
            session.add(
                Message(
                    conversation_id=conv.id,
                    direction="out",
                    text=msg,
                    lang=lang,
                    created_at=now,
                )
            )
            await record_timeline_event(
                session,
                tenant_key_hash=conv.tenant_key_hash,
                awb=conv.awb,
                event_type=TimelineType.REMINDER_SENT,
                actor=TimelineActor.SYSTEM,
                payload={"conversation_id": conv.id},
                correlation_id=conv.id,
                clock=clock,
            )
            await session.commit()
            return msg, False

        msg = render_template(lang, "escalated")
        conv.state = ConvState.ESCALATED.value
        conv.closed_at = now
        shipment.escalated = True
        shipment.status = "escalated"
        shipment.outcome = shipment.outcome or "no_reply"
        shipment.updated_at = now
        session.add(
            Message(
                conversation_id=conv.id,
                direction="out",
                text=msg,
                lang=lang,
                created_at=now,
            )
        )
        await record_timeline_event(
            session,
            tenant_key_hash=conv.tenant_key_hash,
            awb=conv.awb,
            event_type=TimelineType.ESCALATED,
            actor=TimelineActor.SYSTEM,
            payload={"reason": "no_reply_after_reminder"},
            correlation_id=conv.id,
            clock=clock,
        )
        await session.commit()
        return msg, True
