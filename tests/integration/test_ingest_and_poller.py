from __future__ import annotations

from datetime import UTC, datetime

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.webhooks import router as webhooks_router
from app.clock import Clock
from app.config import Settings
from app.db import Base, Shipment, create_engine_and_sessionmaker
from app.security import FieldCipher
from app.timeline import list_timeline_events
from app.tms.client import TMSClient
from app.tms.ingest import tenant_hash
from app.tms.poller import poll_ndr_pages
from tests.fake_tms import FakeTMSState, create_fake_tms_app


def _clock() -> Clock:
    return Clock(now_fn=lambda: datetime(2026, 12, 22, 12, 0, tzinfo=UTC))


async def test_resumable_poller_paginates_and_dedupes() -> None:
    fake_state = FakeTMSState()
    for i in range(5):
        fake_state.seed_sample_ndr(f"DLVPAGE{i}")
    fake_app, _ = create_fake_tms_app(fake_state)

    engine, session_maker = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    cipher = FieldCipher("test-secret")
    clk = _clock()
    client = TMSClient(
        base_url="http://fake-tms",
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        # First tick: max_pages_per_tick=1, per_page=2 -> ingests 2 items, next_page=2
        r1 = await poll_ndr_pages(
            session_maker,
            client,
            api_key="key-1",  # pragma: allowlist secret
            cipher=cipher,
            clock=clk,
            max_pages_per_tick=1,
            per_page=2,
        )
        assert r1.pages_fetched == 1
        assert r1.ingested_count == 2
        assert r1.completed_full_sync is False
        assert r1.next_page == 2

        # Second tick: finish remaining 2 pages (2 + 1 items) -> wraps back to page 1
        r2 = await poll_ndr_pages(
            session_maker,
            client,
            api_key="key-1",  # pragma: allowlist secret
            cipher=cipher,
            clock=clk,
            max_pages_per_tick=5,
            per_page=2,
        )
        assert r2.pages_fetched == 2
        assert r2.ingested_count == 3
        assert r2.completed_full_sync is True
        assert r2.next_page == 1

        # Re-polling does not duplicate existing shipments
        r3 = await poll_ndr_pages(
            session_maker,
            client,
            api_key="key-1",  # pragma: allowlist secret
            cipher=cipher,
            clock=clk,
            max_pages_per_tick=5,
            per_page=2,
        )
        assert r3.ingested_count == 0
    finally:
        await client.close()
        await engine.dispose()


async def test_webhook_ingests_and_dedupes_against_poller() -> None:
    engine, session_maker = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = FastAPI()
    app.include_router(webhooks_router)
    app.state.session_maker = session_maker
    app.state.cipher = FieldCipher("test-secret")
    app.state.clock = _clock()
    app.state.settings = Settings(tms_api_key="key-hook")

    payload = {
        "event": "ndr.created",
        "data": {
            "ndr_id": "NDRHOOK1",
            "awb": "DLVHOOK1",
            "brand": "boAt",
            "reason_code": "COD_NOT_READY",
            "attempt_no": 1,
            "cod_amount": 799,
            "customer": {"name": "Raj", "phone": "9811122233", "preferred_language": "hi"},
            "address": {"line1": "22 Park St", "city": "Delhi", "pincode": "110001"},
            "items": [{"sku": "S1", "name": "Earbuds", "qty": 1}],
        },
    }

    with TestClient(app) as tc:
        r1 = tc.post("/api/webhooks/tms", json=payload)
        assert r1.status_code == 200
        assert r1.json()["created"] is True

        r2 = tc.post("/api/webhooks/tms", json=payload)
        assert r2.status_code == 200
        assert r2.json()["created"] is False

    async with session_maker() as session:
        ship = await session.get(Shipment, (tenant_hash("key-hook"), "DLVHOOK1"))
        assert ship is not None
        assert ship.phone_masked == "98******33"
        events = await list_timeline_events(
            session, tenant_key_hash=tenant_hash("key-hook"), awb="DLVHOOK1"
        )
        assert len(events) == 1
        assert events[0].type == "ndr_ingested"
    await engine.dispose()
