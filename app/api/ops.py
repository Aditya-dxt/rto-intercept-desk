from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.runner import start_conversation
from app.db.models import Conversation, Message, Shipment, TimelineEvent, TMSOutbox
from app.metrics import compute_metrics
from app.timeline import TimelineActor, TimelineType, record_timeline_event
from app.tms.outbox import execute_tms_write, replay_outbox_row

router = APIRouter(prefix="/api/ops", tags=["ops"])


class TakeoverRequest(BaseModel):
    agent_name: str = Field(default="Gurugram Desk", min_length=1, max_length=64)


class OpsReplyRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    agent_name: str = Field(default="Gurugram Desk", min_length=1, max_length=64)


class ModeToggleRequest(BaseModel):
    shadow_mode: bool | None = None
    chaos_enabled: bool | None = None


def _require_ops_password_if_set(request: Request) -> None:
    expected = request.app.state.settings.ops_password.strip()
    if not expected:
        return
    supplied = request.headers.get("X-Ops-Password", "")
    if supplied != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Ops-Password")


def _serialize_shipment_row(s: Shipment, conv: Conversation | None) -> dict[str, Any]:
    return {
        "awb": s.awb,
        "tenant_key_hash": s.tenant_key_hash[:12],
        "ndr_id": s.ndr_id,
        "brand": s.brand,
        "reason_code": s.reason_code,
        "attempt_no": s.attempt_no,
        "cod_amount": s.cod_amount,
        "customer_first_name": (s.customer_name.split()[0] if s.customer_name else "Customer"),
        "phone_masked": s.phone_masked,
        "preferred_language": (conv.language_detected if conv else None) or s.preferred_language,
        "city": (s.address_json or {}).get("city", ""),
        "pincode": (s.address_json or {}).get("pincode", ""),
        "items": s.items_json or [],
        "status": s.status,
        "state": conv.state if conv else "new",
        "conversation_id": conv.id if conv else None,
        "outcome": s.outcome,
        "opted_out": s.opted_out,
        "escalated": s.escalated,
        "taken_over_by": s.taken_over_by,
        "is_seeded": s.is_seeded,
        "ndr_attempted_at": s.ndr_attempted_at.isoformat(),
        "first_contact_at": s.first_contact_at.isoformat() if s.first_contact_at else None,
        "resolved_at": s.resolved_at.isoformat() if s.resolved_at else None,
    }


async def _find_shipment_by_awb(request: Request, awb: str) -> Shipment:
    async with request.app.state.session_maker() as session:
        res = await session.execute(
            select(Shipment).where(Shipment.awb == awb).order_by(Shipment.updated_at.desc())
        )
        ship = res.scalars().first()
        if ship is None:
            raise HTTPException(status_code=404, detail=f"Shipment {awb} not found")
        return ship


@router.get("/shipments")
async def list_shipments(
    request: Request,
    status: str | None = Query(default=None),
    reason_code: str | None = Query(default=None),
    brand: str | None = Query(default=None),
    language: str | None = Query(default=None),
    flagged: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    async with request.app.state.session_maker() as session:
        ships = list(
            (
                await session.execute(
                    select(Shipment).order_by(Shipment.ndr_attempted_at.desc())
                )
            )
            .scalars()
            .all()
        )
        convs = list(
            (
                await session.execute(
                    select(Conversation).order_by(Conversation.created_at.desc())
                )
            )
            .scalars()
            .all()
        )

    latest_conv: dict[tuple[str, str], Conversation] = {}
    for c in convs:
        key = (c.tenant_key_hash, c.awb)
        if key not in latest_conv:
            latest_conv[key] = c

    rows: list[dict[str, Any]] = []
    q_lower = q.strip().lower() if q else None
    for s in ships:
        conv = latest_conv.get((s.tenant_key_hash, s.awb))
        item = _serialize_shipment_row(s, conv)
        if status and item["status"] != status:
            continue
        if reason_code and item["reason_code"] != reason_code:
            continue
        if brand and item["brand"] != brand:
            continue
        if language and (item["preferred_language"] or "unknown") != language:
            continue
        if outcome and item["outcome"] != outcome:
            continue
        if flagged == "escalated" and not item["escalated"]:
            continue
        if flagged == "taken_over" and not item["taken_over_by"]:
            continue
        if flagged == "opted_out" and not item["opted_out"]:
            continue
        if q_lower and (
            q_lower not in item["awb"].lower()
            and q_lower not in item["brand"].lower()
            and q_lower not in item["customer_first_name"].lower()
        ):
            continue
        rows.append(item)

    return {"total": len(rows), "items": rows[:limit]}


@router.get("/shipments/{awb}")
async def get_shipment_detail(awb: str, request: Request) -> dict[str, Any]:
    ship_ref = await _find_shipment_by_awb(request, awb)
    t_hash = ship_ref.tenant_key_hash

    async with request.app.state.session_maker() as session:
        ship = await session.get(Shipment, (t_hash, awb))
        assert ship is not None
        convs = list(
            (
                await session.execute(
                    select(Conversation)
                    .where(Conversation.tenant_key_hash == t_hash, Conversation.awb == awb)
                    .order_by(Conversation.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        conv = convs[0] if convs else None
        msgs: list[Message] = []
        if conv is not None:
            msgs = list(
                (
                    await session.execute(
                        select(Message)
                        .where(Message.conversation_id == conv.id)
                        .order_by(Message.created_at.asc(), Message.id.asc())
                    )
                )
                .scalars()
                .all()
            )
        events = list(
            (
                await session.execute(
                    select(TimelineEvent)
                    .where(TimelineEvent.tenant_key_hash == t_hash, TimelineEvent.awb == awb)
                    .order_by(TimelineEvent.ts.asc(), TimelineEvent.id.asc())
                )
            )
            .scalars()
            .all()
        )
        outbox = list(
            (
                await session.execute(
                    select(TMSOutbox)
                    .where(TMSOutbox.tenant_key_hash == t_hash, TMSOutbox.awb == awb)
                    .order_by(TMSOutbox.created_at.asc(), TMSOutbox.id.asc())
                )
            )
            .scalars()
            .all()
        )

    return {
        "shipment": _serialize_shipment_row(ship, conv),
        "messages": [
            {
                "id": m.id,
                "direction": m.direction,
                "text": m.text,
                "lang": m.lang,
                "llm_usage": m.llm_usage,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ],
        "timeline": [
            {
                "id": e.id,
                "ts": e.ts.isoformat(),
                "type": e.type,
                "actor": e.actor,
                "payload": e.payload,
                "correlation_id": e.correlation_id,
            }
            for e in events
        ],
        "outbox": [
            {
                "id": o.id,
                "action": o.action,
                "canonical_params": o.canonical_params,
                "idempotency_key": o.idempotency_key,
                "status": o.status,
                "attempts": o.attempts,
                "http_status": o.http_status,
                "last_error": o.last_error,
                "response_body": o.response_body,
                "created_at": o.created_at.isoformat(),
                "done_at": o.done_at.isoformat() if o.done_at else None,
            }
            for o in outbox
        ],
    }


@router.post("/shipments/{awb}/takeover")
async def takeover_shipment(
    awb: str, body: TakeoverRequest, request: Request
) -> dict[str, Any]:
    ship_ref = await _find_shipment_by_awb(request, awb)
    clk = request.app.state.clock
    async with request.app.state.session_maker() as session:
        ship = await session.get(Shipment, (ship_ref.tenant_key_hash, awb))
        assert ship is not None
        ship.taken_over_by = body.agent_name
        ship.updated_at = clk.now_ist()
        await record_timeline_event(
            session,
            tenant_key_hash=ship.tenant_key_hash,
            awb=awb,
            event_type=TimelineType.TAKEOVER_STARTED,
            actor=TimelineActor.OPS,
            payload={"agent_name": body.agent_name},
            clock=clk,
        )
        await session.commit()
    request.app.state.ops_bus.publish("takeover", {"awb": awb, "agent_name": body.agent_name})
    return {"ok": True, "awb": awb, "taken_over_by": body.agent_name}


@router.post("/shipments/{awb}/handback")
async def handback_shipment(awb: str, request: Request) -> dict[str, Any]:
    ship_ref = await _find_shipment_by_awb(request, awb)
    clk = request.app.state.clock
    async with request.app.state.session_maker() as session:
        ship = await session.get(Shipment, (ship_ref.tenant_key_hash, awb))
        assert ship is not None
        prev = ship.taken_over_by
        ship.taken_over_by = None
        ship.updated_at = clk.now_ist()
        await record_timeline_event(
            session,
            tenant_key_hash=ship.tenant_key_hash,
            awb=awb,
            event_type=TimelineType.TAKEOVER_ENDED,
            actor=TimelineActor.OPS,
            payload={"previous_agent": prev},
            clock=clk,
        )
        await session.commit()
    request.app.state.ops_bus.publish("handback", {"awb": awb})
    return {"ok": True, "awb": awb, "taken_over_by": None}


@router.post("/shipments/{awb}/reply")
async def send_ops_reply(awb: str, body: OpsReplyRequest, request: Request) -> dict[str, Any]:
    ship_ref = await _find_shipment_by_awb(request, awb)
    clk = request.app.state.clock
    api_key = (
        request.app.state.cipher.decrypt(ship_ref.tenant_key_enc)
        or request.app.state.settings.tms_api_key
        or "seeded-demo-tenant-key"
    )
    conv, _ = await start_conversation(
        request.app.state.session_maker,
        request.app.state.tms_client,
        api_key=api_key,
        awb=awb,
        cipher=request.app.state.cipher,
        clock=clk,
        source="ops",
    )
    async with request.app.state.session_maker() as session:
        ship = await session.get(Shipment, (ship_ref.tenant_key_hash, awb))
        assert ship is not None
        if ship.opted_out:
            raise HTTPException(status_code=409, detail="Customer opted out (STOP); cannot message")
        now = clk.now_ist()
        if ship.taken_over_by is None:
            ship.taken_over_by = body.agent_name
        ship.updated_at = now
        session.add(
            Message(
                conversation_id=conv.id,
                direction="ops",
                text=body.text,
                lang=conv.language_detected,
                created_at=now,
            )
        )
        await record_timeline_event(
            session,
            tenant_key_hash=ship.tenant_key_hash,
            awb=awb,
            event_type=TimelineType.CUSTOMER_MESSAGE,
            actor=TimelineActor.OPS,
            payload={"agent_name": body.agent_name, "direction": "ops", "text": body.text},
            correlation_id=conv.id,
            clock=clk,
        )
        await session.commit()
    request.app.state.ops_bus.publish("ops_reply", {"awb": awb})
    return {"ok": True, "awb": awb, "conversation_id": conv.id}


@router.post("/outbox/{outbox_id}/approve")
async def approve_proposed_write(outbox_id: int, request: Request) -> dict[str, Any]:
    async with request.app.state.session_maker() as session:
        row = await session.get(TMSOutbox, outbox_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Outbox row not found")
        ship = await session.get(Shipment, (row.tenant_key_hash, row.awb))
        api_key = (
            request.app.state.cipher.decrypt(ship.tenant_key_enc)
            if ship is not None and ship.tenant_key_enc
            else request.app.state.settings.tms_api_key
        )
        if not api_key:
            raise HTTPException(status_code=400, detail="Missing TMS key for shipment")
        awb = row.awb
        action = row.action
        params = dict(row.canonical_params)

    res = await execute_tms_write(
        request.app.state.session_maker,
        request.app.state.tms_client,
        api_key=api_key,
        awb=awb,
        action=action,
        params=params,
        locks=request.app.state.shipment_locks,
        clock=request.app.state.clock,
        shadow_mode=False,
    )
    request.app.state.ops_bus.publish("outbox_approved", {"awb": awb, "outbox_id": outbox_id})
    return {"ok": True, "status": res.status, "idempotency_key": res.idempotency_key}


@router.post("/outbox/{outbox_id}/replay")
async def replay_outbox(outbox_id: int, request: Request) -> dict[str, Any]:
    try:
        res = await replay_outbox_row(
            request.app.state.session_maker,
            request.app.state.tms_client,
            outbox_id=outbox_id,
            cipher=request.app.state.cipher,
            locks=request.app.state.shipment_locks,
            clock=request.app.state.clock,
            fallback_api_key=request.app.state.settings.tms_api_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    request.app.state.ops_bus.publish("outbox_replayed", {"outbox_id": outbox_id, "awb": res.awb})
    return {
        "ok": True,
        "id": res.id,
        "awb": res.awb,
        "idempotency_key": res.idempotency_key,
        "status": res.status,
        "response_body": res.response_body,
    }


@router.get("/metrics")
async def get_metrics(request: Request) -> dict[str, Any]:
    async with request.app.state.session_maker() as session:
        snap = await compute_metrics(session)
        return asdict(snap)


@router.get("/tms/health")
async def get_tms_health(request: Request) -> dict[str, Any]:
    clk = request.app.state.clock
    now = clk.now_ist()
    async with request.app.state.session_maker() as session:
        rows = list((await session.execute(select(TMSOutbox))).scalars().all())

    counts = {"pending": 0, "in_flight": 0, "done": 0, "failed": 0, "proposed": 0}
    oldest_pending_sec: float | None = None
    for r in rows:
        counts[r.status] = counts.get(r.status, 0) + 1
        if r.status in ("pending", "in_flight"):
            age = max(0.0, (now - r.created_at).total_seconds())
            if oldest_pending_sec is None or age > oldest_pending_sec:
                oldest_pending_sec = age

    return {
        "buckets": request.app.state.buckets.health_report(),
        "outbox_counts": counts,
        "oldest_pending_seconds": round(oldest_pending_sec, 1)
        if oldest_pending_sec is not None
        else None,
        "shadow_mode": bool(request.app.state.shadow_mode),
        "chaos_enabled": bool(request.app.state.chaos_enabled),
    }


@router.post("/settings/modes")
async def update_modes(body: ModeToggleRequest, request: Request) -> dict[str, Any]:
    _require_ops_password_if_set(request)
    if body.shadow_mode is not None:
        request.app.state.shadow_mode = body.shadow_mode
    if body.chaos_enabled is not None:
        request.app.state.chaos_enabled = body.chaos_enabled
        request.app.state.tms_client.chaos_enabled = body.chaos_enabled
    request.app.state.ops_bus.publish(
        "modes_updated",
        {
            "shadow_mode": request.app.state.shadow_mode,
            "chaos_enabled": request.app.state.chaos_enabled,
        },
    )
    return {
        "shadow_mode": request.app.state.shadow_mode,
        "chaos_enabled": request.app.state.chaos_enabled,
    }


@router.get("/eval-results")
async def get_eval_results() -> dict[str, Any]:
    p = Path("data/eval_results.json")
    if not p.exists():
        return {"available": False}
    return {"available": True, **json.loads(p.read_text(encoding="utf-8"))}


@router.get("/stream")
async def stream_ops_events(request: Request) -> StreamingResponse:
    bus = request.app.state.ops_bus
    q = bus.subscribe()

    async def _gen() -> AsyncIterator[str]:
        try:
            yield 'data: {"type":"connected"}\n\n'
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {msg}\n\n"
                except TimeoutError:
                    yield 'data: {"type":"ping"}\n\n'
        finally:
            bus.unsubscribe(q)

    return StreamingResponse(_gen(), media_type="text/event-stream")
