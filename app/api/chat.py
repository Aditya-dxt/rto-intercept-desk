from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.runner import (
    ConversationNotFoundError,
    ShipmentNotFoundError,
    process_customer_message,
    start_conversation,
    trigger_no_reply_tick,
)
from app.db.models import Conversation, Shipment
from app.timeline import TimelineActor, TimelineType, record_timeline_event

router = APIRouter(prefix="/api/chat", tags=["chat"])


class StartChatResponse(BaseModel):
    conversation_id: str
    awb: str
    messages: list[str]


class ChatMessageRequest(BaseModel):
    text: str = Field(default="")


class ChatMessageResponse(BaseModel):
    messages: list[str]


@router.post("/shipments/{awb}/start", response_model=StartChatResponse)
async def start_simulator_chat(awb: str, request: Request) -> StartChatResponse:
    async with request.app.state.session_maker() as session:
        ship = (
            (
                await session.execute(
                    select(Shipment).where(Shipment.awb == awb).order_by(Shipment.updated_at.desc())
                )
            )
            .scalars()
            .first()
        )
    if ship is None:
        api_key = request.app.state.settings.tms_api_key
        if not api_key:
            raise HTTPException(status_code=404, detail=f"Shipment {awb} not found")
    else:
        api_key = (
            request.app.state.cipher.decrypt(ship.tenant_key_enc)
            or request.app.state.settings.tms_api_key
            or "seeded-demo-tenant-key"
        )

    try:
        conv, msgs = await start_conversation(
            request.app.state.session_maker,
            request.app.state.tms_client,
            api_key=api_key,
            awb=awb,
            cipher=request.app.state.cipher,
            clock=request.app.state.clock,
            source="simulator",
        )
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    request.app.state.ops_bus.publish("chat_started", {"awb": awb, "conversation_id": conv.id})
    return StartChatResponse(conversation_id=conv.id, awb=awb, messages=msgs)


@router.post("/conversations/{conversation_id}/messages", response_model=ChatMessageResponse)
async def send_simulator_message(
    conversation_id: str,
    body: ChatMessageRequest,
    request: Request,
) -> ChatMessageResponse:
    settings = request.app.state.settings
    try:
        replies = await process_customer_message(
            request.app.state.session_maker,
            request.app.state.tms_client,
            conversation_id=conversation_id,
            text=body.text,
            cipher=request.app.state.cipher,
            locks=request.app.state.shipment_locks,
            llm_client=request.app.state.llm_client,
            clock=request.app.state.clock,
            require_confirmation=settings.require_confirmation_in_eval,
            shadow_mode=request.app.state.shadow_mode,
            fallback_api_key=settings.tms_api_key,
        )
    except (ConversationNotFoundError, ShipmentNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    request.app.state.ops_bus.publish("chat_message", {"conversation_id": conversation_id})
    return ChatMessageResponse(messages=replies)


@router.post("/conversations/{conversation_id}/no-reply-tick")
async def fast_forward_no_reply(conversation_id: str, request: Request) -> dict[str, Any]:
    try:
        msg, escalated = await trigger_no_reply_tick(
            request.app.state.session_maker,
            conversation_id=conversation_id,
            clock=request.app.state.clock,
        )
    except (ConversationNotFoundError, ShipmentNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    request.app.state.ops_bus.publish(
        "no_reply_tick", {"conversation_id": conversation_id, "escalated": escalated}
    )
    return {"message": msg, "escalated": escalated}


@router.post("/conversations/{conversation_id}/voice-turn", response_model=ChatMessageResponse)
async def simulate_voice_call_turn(
    conversation_id: str,
    body: ChatMessageRequest,
    request: Request,
) -> ChatMessageResponse:
    """Outbound voice-call simulator fallback sharing the same state machine and opt-out rules."""
    async with request.app.state.session_maker() as session:
        conv = await session.get(Conversation, conversation_id)
        if conv is None:
            raise HTTPException(status_code=404, detail=f"Conversation {conversation_id} not found")
        ship = await session.get(Shipment, (conv.tenant_key_hash, conv.awb))
        if ship is not None and ship.opted_out:
            return ChatMessageResponse(messages=[])
        if ship is not None and not ship.taken_over_by:
            await record_timeline_event(
                session,
                tenant_key_hash=conv.tenant_key_hash,
                awb=conv.awb,
                event_type=TimelineType.VOICE_CALL,
                actor=TimelineActor.SYSTEM,
                payload={"channel": "browser_voice_sim", "transcript_len": len(body.text)},
                correlation_id=conversation_id,
                clock=request.app.state.clock,
            )
            await session.commit()

    settings = request.app.state.settings
    try:
        replies = await process_customer_message(
            request.app.state.session_maker,
            request.app.state.tms_client,
            conversation_id=conversation_id,
            text=body.text,
            cipher=request.app.state.cipher,
            locks=request.app.state.shipment_locks,
            llm_client=request.app.state.llm_client,
            clock=request.app.state.clock,
            require_confirmation=settings.require_confirmation_in_eval,
            shadow_mode=request.app.state.shadow_mode,
            fallback_api_key=settings.tms_api_key,
        )
    except (ConversationNotFoundError, ShipmentNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    request.app.state.ops_bus.publish("voice_turn", {"conversation_id": conversation_id})
    return ChatMessageResponse(messages=replies)
