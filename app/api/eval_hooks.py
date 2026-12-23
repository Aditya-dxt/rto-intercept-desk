from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.agent.runner import (
    ConversationNotFoundError,
    ShipmentNotFoundError,
    process_customer_message,
    start_conversation,
)

router = APIRouter(prefix="/api/eval", tags=["eval"])


class CreateEvalConversationRequest(BaseModel):
    awb: str = Field(min_length=1, max_length=64)
    tms_api_key: str = Field(min_length=1)


class EvalMessageItem(BaseModel):
    text: str


class CreateEvalConversationResponse(BaseModel):
    conversation_id: str
    messages: list[EvalMessageItem]


class SendEvalMessageRequest(BaseModel):
    text: str = Field(default="")


class SendEvalMessageResponse(BaseModel):
    messages: list[EvalMessageItem]


def _ensure_eval_enabled(request: Request) -> None:
    if not request.app.state.settings.enable_eval_hooks:
        raise HTTPException(status_code=404, detail="Eval hooks are disabled")


@router.post("/conversations", response_model=CreateEvalConversationResponse)
async def create_eval_conversation(
    body: CreateEvalConversationRequest,
    request: Request,
) -> CreateEvalConversationResponse:
    _ensure_eval_enabled(request)
    try:
        conv, msgs = await start_conversation(
            request.app.state.session_maker,
            request.app.state.tms_client,
            api_key=body.tms_api_key,
            awb=body.awb,
            cipher=request.app.state.cipher,
            clock=request.app.state.clock,
            source="eval",
        )
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return CreateEvalConversationResponse(
        conversation_id=conv.id,
        messages=[EvalMessageItem(text=m) for m in msgs],
    )


@router.post("/conversations/{conversation_id}/messages", response_model=SendEvalMessageResponse)
async def send_eval_message(
    conversation_id: str,
    body: SendEvalMessageRequest,
    request: Request,
) -> SendEvalMessageResponse:
    _ensure_eval_enabled(request)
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

    return SendEvalMessageResponse(messages=[EvalMessageItem(text=m) for m in replies])
