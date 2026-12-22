from __future__ import annotations

from datetime import UTC, datetime

from app.clock import Clock
from app.db import Base, Shipment, create_engine_and_sessionmaker
from app.timeline import (
    TimelineActor,
    TimelineType,
    list_timeline_events,
    record_timeline_event,
)


async def test_timeline_writer_masks_pii_and_preserves_order() -> None:
    engine, session_maker = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        clk = Clock(now_fn=lambda: datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
        async with session_maker() as session:
            now = clk.now_ist()
            session.add(
                Shipment(
                    tenant_key_hash="t1",
                    awb="AWB1",
                    tenant_key_enc="enc",
                    ndr_id="NDR1",
                    brand="Wakefit",
                    reason_code="ADDRESS_ISSUE",
                    attempt_no=1,
                    courier_remark="wrong address",
                    cod_amount=499,
                    customer_name="Asha",
                    phone_enc="enc",
                    phone_masked="98******10",
                    preferred_language="en",
                    address_json={"line1": "10 Main", "city": "Pune", "pincode": "411001"},
                    items_json=[{"name": "Pillow", "qty": 1}],
                    ndr_attempted_at=now,
                    status="open",
                    created_at=now,
                    updated_at=now,
                )
            )
            await record_timeline_event(
                session,
                tenant_key_hash="t1",
                awb="AWB1",
                event_type=TimelineType.NDR_INGESTED,
                actor=TimelineActor.SYSTEM,
                payload={"phone": "9876543210", "line1": "Flat 401, MG Road"},
                clock=clk,
            )
            await record_timeline_event(
                session,
                tenant_key_hash="t1",
                awb="AWB1",
                event_type=TimelineType.WRITE_ATTEMPT,
                actor=TimelineActor.TMS,
                payload={"idempotency_key": "reattempt-abc"},
                clock=clk,
            )
            await session.commit()

            events = await list_timeline_events(session, tenant_key_hash="t1", awb="AWB1")
            assert [e.type for e in events] == ["ndr_ingested", "write_attempt"]
            assert "9876543210" not in str(events[0].payload)
            assert "Flat 401, MG Road" not in str(events[0].payload)
            assert events[0].payload["phone"] == "98******10"
            assert events[0].payload["line1"] == "[MASKED_ADDRESS]"
    finally:
        await engine.dispose()
