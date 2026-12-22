from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import httpx

from app.clock import Clock
from app.db import Base, TMSOutbox, create_engine_and_sessionmaker
from app.security import FieldCipher
from app.timeline import list_timeline_events
from app.tms.client import TMSClient
from app.tms.idempotency import build_idempotency_key
from app.tms.ingest import ingest_ndr_event, tenant_hash
from app.tms.outbox import (
    ShipmentLockRegistry,
    execute_tms_write,
    replay_outbox_row,
    sweep_pending_outbox,
)
from app.tms.ratelimit import key_fingerprint
from app.tms.retry import RetryPolicy
from tests.fake_tms import FakeTMSState, create_fake_tms_app


def _clock() -> Clock:
    return Clock(now_fn=lambda: datetime(2026, 12, 22, 9, 0, tzinfo=UTC))


async def _seed_local_shipment(session_maker, api_key: str, awb: str, cipher: FieldCipher) -> None:
    async with session_maker() as session:
        await ingest_ndr_event(
            session,
            api_key=api_key,
            raw_ndr={
                "ndr_id": f"NDR-{awb}",
                "awb": awb,
                "brand": "Bewakoof",
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "attempt_no": 1,
                "cod_amount": 599,
                "customer": {"name": "Rohan", "phone": "9876543210", "preferred_language": "en"},
                "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560038"},
                "items": [{"sku": "S1", "name": "Tee", "qty": 1}],
            },
            cipher=cipher,
            clock=_clock(),
            source="test",
        )
        await session.commit()


async def test_outbox_reconciles_when_all_write_responses_drop() -> None:
    fake_state = FakeTMSState(drop_next_write_responses=10)
    fake_state.seed_sample_ndr("DLVREC1")
    fake_app, st = create_fake_tms_app(fake_state)

    engine, session_maker = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    cipher = FieldCipher("secret")
    clk = _clock()
    client = TMSClient(
        base_url="http://fake-tms",
        retry_policy=RetryPolicy(max_attempts=3, base_delay_seconds=0.01, max_delay_seconds=0.02),
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_local_shipment(session_maker, "k-rec", "DLVREC1", cipher)

        row = await execute_tms_write(
            session_maker,
            client,
            api_key="k-rec",  # pragma: allowlist secret
            awb="DLVREC1",
            action="reattempt",
            params={"date": "2026-12-23", "slot": "morning", "note": "gate 2"},
            locks=ShipmentLockRegistry(),
            clock=clk,
        )
        assert row.status == "done"
        assert row.response_body is not None
        assert row.response_body["reconciled"] is True
        assert len(st.bookings) == 1

        async with session_maker() as session:
            events = await list_timeline_events(
                session, tenant_key_hash=tenant_hash("k-rec"), awb="DLVREC1"
            )
            types = [e.type for e in events]
            assert "write_attempt" in types
            assert "write_retry" in types
            assert "write_success" in types
    finally:
        await client.close()
        await engine.dispose()


async def test_outbox_parallel_calls_and_replay_produce_single_booking() -> None:
    fake_state = FakeTMSState()
    fake_state.seed_sample_ndr("DLVPAR1")
    fake_app, st = create_fake_tms_app(fake_state)

    engine, session_maker = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    cipher = FieldCipher("secret")
    clk = _clock()
    locks = ShipmentLockRegistry()
    client = TMSClient(
        base_url="http://fake-tms",
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_local_shipment(session_maker, "k-par", "DLVPAR1", cipher)

        r1, r2 = await asyncio.gather(
            execute_tms_write(
                session_maker,
                client,
                api_key="k-par",  # pragma: allowlist secret
                awb="DLVPAR1",
                action="payment_mode",
                params={"mode": "prepaid"},
                locks=locks,
                clock=clk,
            ),
            execute_tms_write(
                session_maker,
                client,
                api_key="k-par",  # pragma: allowlist secret
                awb="DLVPAR1",
                action="payment_mode",
                params={"mode": "prepaid"},
                locks=locks,
                clock=clk,
            ),
        )
        assert r1.idempotency_key == r2.idempotency_key
        assert len(st.bookings) == 1

        replayed = await replay_outbox_row(
            session_maker,
            client,
            outbox_id=r1.id,
            cipher=cipher,
            locks=locks,
            clock=clk,
        )
        assert replayed.status == "done"
        assert len(st.bookings) == 1
    finally:
        await client.close()
        await engine.dispose()


async def test_startup_sweep_completes_crashed_in_flight_write_once() -> None:
    fake_state = FakeTMSState()
    fake_state.seed_sample_ndr("DLVSWP1")
    fake_app, st = create_fake_tms_app(fake_state)

    engine, session_maker = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    cipher = FieldCipher("secret")
    clk = _clock()
    locks = ShipmentLockRegistry()
    client = TMSClient(
        base_url="http://fake-tms",
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_local_shipment(session_maker, "k-swp", "DLVSWP1", cipher)

        params = {"reason": "customer_refused"}
        idem_key = build_idempotency_key(key_fingerprint("k-swp"), "DLVSWP1", "rto", params)
        async with session_maker() as session:
            session.add(
                TMSOutbox(
                    tenant_key_hash=tenant_hash("k-swp"),
                    awb="DLVSWP1",
                    action="rto",
                    canonical_params=params,
                    idempotency_key=idem_key,
                    status="in_flight",
                    attempts=1,
                    created_at=clk.now_ist(),
                )
            )
            await session.commit()

        swept = await sweep_pending_outbox(
            session_maker, client, cipher=cipher, locks=locks, clock=clk
        )
        assert swept == 1
        assert len(st.bookings) == 1
        assert st.bookings[0]["idempotency_key"] == idem_key
    finally:
        await client.close()
        await engine.dispose()


async def test_shadow_mode_proposes_write_without_calling_tms() -> None:
    fake_state = FakeTMSState()
    fake_state.seed_sample_ndr("DLVSHD1")
    fake_app, st = create_fake_tms_app(fake_state)

    engine, session_maker = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    cipher = FieldCipher("secret")
    clk = _clock()
    client = TMSClient(
        base_url="http://fake-tms",
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await _seed_local_shipment(session_maker, "k-shd", "DLVSHD1", cipher)

        row = await execute_tms_write(
            session_maker,
            client,
            api_key="k-shd",  # pragma: allowlist secret
            awb="DLVSHD1",
            action="opt_out",
            params={},
            locks=ShipmentLockRegistry(),
            clock=clk,
            shadow_mode=True,
        )
        assert row.status == "proposed"
        assert len(st.bookings) == 0
    finally:
        await client.close()
        await engine.dispose()
