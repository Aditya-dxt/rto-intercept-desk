from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clock import Clock, default_clock
from app.db.models import Shipment, TMSOutbox
from app.security import FieldCipher
from app.timeline import TimelineActor, TimelineType, record_timeline_event
from app.tms.client import PincodeNotServiceableError, TMSClient
from app.tms.idempotency import build_idempotency_key
from app.tms.ingest import tenant_hash
from app.tms.ratelimit import key_fingerprint
from app.tms.retry import NonRetryableTMSError, RetryExhaustedError

_OUTCOME_BY_ACTION = {
    "reattempt": "reattempt",
    "address": "address_update",
    "payment_mode": "prepaid",
    "rto": "rto",
    "opt_out": "opt_out",
}

_TMS_TIMELINE_EVENT_BY_ACTION = {
    "reattempt": "REATTEMPT_SCHEDULED",
    "address": "ADDRESS_UPDATED",
    "payment_mode": "PAYMENT_MODE_PREPAID",
    "rto": "RTO_CONFIRMED",
    "opt_out": "OPTED_OUT",
}


class ShipmentLockRegistry:
    """Serializes writes per (tenant, awb) so parallel turns cannot double-write."""

    def __init__(self) -> None:
        self._locks: dict[tuple[str, str], asyncio.Lock] = {}

    def for_shipment(self, t_hash: str, awb: str) -> asyncio.Lock:
        key = (t_hash, awb)
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock


def _is_reconciled(action: str, shipment_payload: dict[str, Any]) -> bool:
    expected_event = _TMS_TIMELINE_EVENT_BY_ACTION.get(action)
    timeline = shipment_payload.get("timeline") or []
    for entry in timeline:
        if str(entry.get("event", "")).upper() == expected_event:
            return True
    if action == "opt_out" and shipment_payload.get("opted_out") is True:
        return True
    status = str(shipment_payload.get("status", "")).lower()
    return action in status


async def _dispatch_to_tms(
    tms_client: TMSClient,
    *,
    api_key: str,
    awb: str,
    action: str,
    params: dict[str, Any],
    idempotency_key: str,
    on_retry: Callable[[int, str, float], Awaitable[None] | None],
) -> dict[str, Any]:
    if action == "reattempt":
        target_date = date.fromisoformat(str(params["date"]))
        return await tms_client.schedule_reattempt(
            api_key,
            awb,
            target_date=target_date,
            slot=str(params["slot"]),
            note=str(params.get("note", "")),
            idempotency_key=idempotency_key,
            on_retry=on_retry,
        )
    if action == "address":
        return await tms_client.update_address(
            api_key,
            awb,
            line1=str(params["line1"]),
            landmark=str(params["landmark"]),
            city=str(params["city"]),
            pincode=str(params["pincode"]),
            idempotency_key=idempotency_key,
            on_retry=on_retry,
        )
    if action == "payment_mode":
        return await tms_client.switch_prepaid(
            api_key, awb, idempotency_key=idempotency_key, on_retry=on_retry
        )
    if action == "rto":
        return await tms_client.mark_rto(
            api_key,
            awb,
            reason=str(params.get("reason", "customer_refused")),
            idempotency_key=idempotency_key,
            on_retry=on_retry,
        )
    if action == "opt_out":
        return await tms_client.opt_out(
            api_key, awb, idempotency_key=idempotency_key, on_retry=on_retry
        )
    raise ValueError(f"Unsupported TMS outbox action: {action}")


async def execute_tms_write(
    session_maker: async_sessionmaker[AsyncSession],
    tms_client: TMSClient,
    *,
    api_key: str,
    awb: str,
    action: str,
    params: dict[str, Any],
    locks: ShipmentLockRegistry,
    clock: Clock = default_clock,
    shadow_mode: bool = False,
    correlation_id: str | None = None,
) -> TMSOutbox:
    """Persist an outbox row before calling TMS and execute with idempotent recovery."""
    t_hash = tenant_hash(api_key)
    idem_key = build_idempotency_key(key_fingerprint(api_key), awb, action, params)

    async with locks.for_shipment(t_hash, awb):
        # Step 1: Insert or reuse durable outbox row BEFORE any HTTP call.
        async with session_maker() as session:
            existing_res = await session.execute(
                select(TMSOutbox).where(TMSOutbox.idempotency_key == idem_key)
            )
            row = existing_res.scalar_one_or_none()
            if row is not None and row.status == "done":
                return row

            if row is None:
                row = TMSOutbox(
                    tenant_key_hash=t_hash,
                    awb=awb,
                    action=action,
                    canonical_params=params,
                    idempotency_key=idem_key,
                    status="proposed" if shadow_mode else "pending",
                    attempts=0,
                    created_at=clock.now_ist(),
                )
                session.add(row)
                await session.flush()

                if shadow_mode:
                    await record_timeline_event(
                        session,
                        tenant_key_hash=t_hash,
                        awb=awb,
                        event_type=TimelineType.WRITE_PROPOSED,
                        actor=TimelineActor.SYSTEM,
                        payload={"action": action, "idempotency_key": idem_key, "params": params},
                        correlation_id=correlation_id,
                        clock=clock,
                    )
                    await session.commit()
                    return row

            row.status = "in_flight"
            row.attempts += 1
            await record_timeline_event(
                session,
                tenant_key_hash=t_hash,
                awb=awb,
                event_type=TimelineType.WRITE_ATTEMPT,
                actor=TimelineActor.TMS,
                payload={
                    "action": action,
                    "attempt": row.attempts,
                    "idempotency_key": idem_key,
                },
                correlation_id=correlation_id,
                clock=clock,
            )
            await session.commit()
            outbox_id = row.id

        retry_notes: list[dict[str, Any]] = []

        async def _on_retry(attempt: int, reason: str, delay: float) -> None:
            retry_notes.append({"attempt": attempt, "reason": reason, "delay": round(delay, 3)})

        # Step 2: Execute against TMS using the persisted idempotency key.
        resp_body: dict[str, Any] | None = None
        err_msg: str | None = None
        http_status: int | None = None
        succeeded = False
        reconciled = False

        try:
            resp_body = await _dispatch_to_tms(
                tms_client,
                api_key=api_key,
                awb=awb,
                action=action,
                params=params,
                idempotency_key=idem_key,
                on_retry=_on_retry,
            )
            http_status = 200
            succeeded = True
        except PincodeNotServiceableError as exc:
            http_status = 422
            err_msg = str(exc)
        except NonRetryableTMSError as exc:
            http_status = exc.status_code
            err_msg = str(exc)
        except RetryExhaustedError as exc:
            err_msg = str(exc)
            # Reconcile ambiguous writes (e.g. dropped response after commit) via GET shipment.
            try:
                ship_state = await tms_client.get_shipment(api_key, awb)
                if _is_reconciled(action, ship_state):
                    succeeded = True
                    reconciled = True
                    http_status = 200
                    resp_body = {"reconciled": True, "tms_status": ship_state.get("status")}
            except Exception as rec_exc:  # pragma: no cover - defensive fallback
                err_msg = f"{err_msg}; reconcile_error={rec_exc}"

        # Step 3: Persist final outbox state, shipment outcome, and timeline events.
        async with session_maker() as session:
            row = await session.get(TMSOutbox, outbox_id)
            assert row is not None
            for note in retry_notes:
                await record_timeline_event(
                    session,
                    tenant_key_hash=t_hash,
                    awb=awb,
                    event_type=TimelineType.WRITE_RETRY,
                    actor=TimelineActor.TMS,
                    payload={"action": action, "idempotency_key": idem_key, **note},
                    correlation_id=correlation_id,
                    clock=clock,
                )

            if succeeded:
                row.status = "done"
                row.http_status = http_status
                row.response_body = resp_body
                row.last_error = None
                row.done_at = clock.now_ist()

                shipment = await session.get(Shipment, (t_hash, awb))
                if shipment is not None:
                    shipment.outcome = _OUTCOME_BY_ACTION.get(action, action)
                    shipment.status = "opted_out" if action == "opt_out" else "resolved"
                    if action == "opt_out":
                        shipment.opted_out = True
                    shipment.resolved_at = shipment.resolved_at or clock.now_ist()
                    shipment.updated_at = clock.now_ist()

                await record_timeline_event(
                    session,
                    tenant_key_hash=t_hash,
                    awb=awb,
                    event_type=TimelineType.WRITE_SUCCESS,
                    actor=TimelineActor.TMS,
                    payload={
                        "action": action,
                        "idempotency_key": idem_key,
                        "reconciled": reconciled,
                    },
                    correlation_id=correlation_id,
                    clock=clock,
                )
            else:
                row.status = "failed"
                row.http_status = http_status
                row.last_error = err_msg
                await record_timeline_event(
                    session,
                    tenant_key_hash=t_hash,
                    awb=awb,
                    event_type=TimelineType.WRITE_FAILED,
                    actor=TimelineActor.TMS,
                    payload={
                        "action": action,
                        "idempotency_key": idem_key,
                        "http_status": http_status,
                        "error": err_msg,
                    },
                    correlation_id=correlation_id,
                    clock=clock,
                )
            await session.commit()
            return row


async def replay_outbox_row(
    session_maker: async_sessionmaker[AsyncSession],
    tms_client: TMSClient,
    *,
    outbox_id: int,
    cipher: FieldCipher,
    locks: ShipmentLockRegistry,
    clock: Clock = default_clock,
    fallback_api_key: str = "",
) -> TMSOutbox:
    """Re-drive or replay an outbox row with its original Idempotency-Key."""
    async with session_maker() as session:
        row = await session.get(TMSOutbox, outbox_id)
        if row is None:
            raise ValueError(f"Outbox row {outbox_id} not found")
        shipment = await session.get(Shipment, (row.tenant_key_hash, row.awb))
        api_key = (
            cipher.decrypt(shipment.tenant_key_enc)
            if shipment is not None and shipment.tenant_key_enc
            else ""
        ) or fallback_api_key
        if not api_key:
            raise ValueError("Missing tenant API key for outbox replay")
        awb = row.awb
        action = row.action
        params = dict(row.canonical_params)
        idem_key = row.idempotency_key

    async with locks.for_shipment(tenant_hash(api_key), awb):
        resp = await _dispatch_to_tms(
            tms_client,
            api_key=api_key,
            awb=awb,
            action=action,
            params=params,
            idempotency_key=idem_key,
            on_retry=lambda _a, _r, _d: None,
        )
        async with session_maker() as session:
            row = await session.get(TMSOutbox, outbox_id)
            assert row is not None
            row.status = "done"
            row.http_status = 200
            row.response_body = resp
            row.done_at = row.done_at or clock.now_ist()
            await record_timeline_event(
                session,
                tenant_key_hash=row.tenant_key_hash,
                awb=awb,
                event_type=TimelineType.WRITE_SUCCESS,
                actor=TimelineActor.TMS,
                payload={"action": action, "idempotency_key": idem_key, "replayed": True},
                clock=clock,
            )
            await session.commit()
            return row


async def sweep_pending_outbox(
    session_maker: async_sessionmaker[AsyncSession],
    tms_client: TMSClient,
    *,
    cipher: FieldCipher,
    locks: ShipmentLockRegistry,
    clock: Clock = default_clock,
    fallback_api_key: str = "",
) -> int:
    """Re-drive pending and in_flight outbox rows left over from a crash or restart."""
    async with session_maker() as session:
        res = await session.execute(
            select(TMSOutbox)
            .where(TMSOutbox.status.in_(["pending", "in_flight"]))
            .order_by(TMSOutbox.created_at.asc())
        )
        rows = list(res.scalars().all())

    swept = 0
    for row in rows:
        async with session_maker() as session:
            shipment = await session.get(Shipment, (row.tenant_key_hash, row.awb))
            api_key = (
                cipher.decrypt(shipment.tenant_key_enc)
                if shipment is not None and shipment.tenant_key_enc
                else ""
            ) or fallback_api_key
        if not api_key:
            continue
        await execute_tms_write(
            session_maker,
            tms_client,
            api_key=api_key,
            awb=row.awb,
            action=row.action,
            params=dict(row.canonical_params),
            locks=locks,
            clock=clock,
        )
        swept += 1
    return swept
