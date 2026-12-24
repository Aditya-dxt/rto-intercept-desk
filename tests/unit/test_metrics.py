from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.db import Base, Conversation, Message, Shipment, TMSOutbox, create_engine_and_sessionmaker
from app.metrics import compute_metrics


async def test_metrics_counts_only_tms_confirmed_rescues() -> None:
    engine, sm = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        t0 = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
        async with sm() as session:
            # 1. Rescued reattempt with done outbox row (contacted in 10m, resolved in 20m)
            session.add(
                Shipment(
                    tenant_key_hash="t1",
                    awb="A1",
                    tenant_key_enc="e",
                    ndr_id="N1",
                    brand="boAt",
                    reason_code="CUSTOMER_NOT_REACHABLE",
                    attempt_no=1,
                    courier_remark="",
                    cod_amount=500,
                    customer_name="C1",
                    phone_enc="e",
                    phone_masked="98******01",
                    preferred_language="en",
                    address_json={},
                    items_json=[],
                    ndr_attempted_at=t0,
                    status="resolved",
                    outcome="reattempt",
                    first_contact_at=t0 + timedelta(minutes=10),
                    resolved_at=t0 + timedelta(minutes=20),
                    created_at=t0,
                    updated_at=t0,
                )
            )
            session.add(
                TMSOutbox(
                    tenant_key_hash="t1",
                    awb="A1",
                    action="reattempt",
                    canonical_params={},
                    idempotency_key="k1",
                    status="done",
                    attempts=1,
                    created_at=t0,
                )
            )
            # 2. RTO shipment with done outbox row -> NOT counted as rescued
            session.add(
                Shipment(
                    tenant_key_hash="t1",
                    awb="A2",
                    tenant_key_enc="e",
                    ndr_id="N2",
                    brand="Wakefit",
                    reason_code="CUSTOMER_REFUSED",
                    attempt_no=1,
                    courier_remark="",
                    cod_amount=700,
                    customer_name="C2",
                    phone_enc="e",
                    phone_masked="98******02",
                    preferred_language="hi",
                    address_json={},
                    items_json=[],
                    ndr_attempted_at=t0,
                    status="resolved",
                    outcome="rto",
                    first_contact_at=t0 + timedelta(minutes=45),
                    resolved_at=t0 + timedelta(minutes=60),
                    created_at=t0,
                    updated_at=t0,
                )
            )
            session.add(
                TMSOutbox(
                    tenant_key_hash="t1",
                    awb="A2",
                    action="rto",
                    canonical_params={},
                    idempotency_key="k2",
                    status="done",
                    attempts=1,
                    created_at=t0,
                )
            )
            session.add(
                Conversation(
                    id="conv-1",
                    tenant_key_hash="t1",
                    awb="A1",
                    language_detected="en",
                    state="done",
                    state_data={},
                    created_at=t0,
                )
            )
            session.add(
                Message(
                    conversation_id="conv-1",
                    direction="out",
                    text="Done",
                    lang="en",
                    llm_usage={"cost_inr": 0.05},
                    created_at=t0,
                )
            )
            await session.commit()

        async with sm() as session:
            snap = await compute_metrics(session, rto_freight_midpoint_inr=175)
            assert snap.total_shipments == 2
            assert snap.contacted_count == 2
            assert snap.within_30m_sla_count == 1
            assert snap.resolved_count == 2
            assert snap.rescued_count == 1
            assert snap.rescued_rate_pct == 50.0
            assert snap.median_ttr_minutes == 40.0
            assert snap.estimated_savings_inr == 175.0
            assert snap.cost_per_rescued_inr is not None
            assert snap.cost_per_rescued_inr < 1.0
    finally:
        await engine.dispose()
