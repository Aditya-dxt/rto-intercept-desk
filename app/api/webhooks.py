from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.tms.ingest import ingest_ndr_event

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


class TMSWebhookPayload(BaseModel):
    event: str = Field(default="ndr.created")
    data: dict[str, Any] | None = None
    ndr_id: str | None = None
    awb: str | None = None


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    session_maker = request.app.state.session_maker
    async with session_maker() as session:
        yield session


@router.post("/tms")
async def receive_tms_webhook(
    payload: TMSWebhookPayload,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    raw_ndr = payload.data if payload.data is not None else payload.model_dump()
    if not raw_ndr.get("awb") or not raw_ndr.get("ndr_id"):
        raise HTTPException(status_code=422, detail="Webhook payload must include awb and ndr_id")

    api_key = request.app.state.settings.tms_api_key
    if not api_key:
        raise HTTPException(status_code=503, detail="Default TMS_API_KEY is not configured")

    shipment, created = await ingest_ndr_event(
        session,
        api_key=api_key,
        raw_ndr=raw_ndr,
        cipher=request.app.state.cipher,
        clock=request.app.state.clock,
        source="webhook",
    )
    await session.commit()
    return {"ok": True, "awb": shipment.awb, "ndr_id": shipment.ndr_id, "created": created}
