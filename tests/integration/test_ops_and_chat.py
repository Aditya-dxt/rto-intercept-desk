from __future__ import annotations

from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient

from app.agent.llm import FakeLLMClient
from app.clock import Clock
from app.config import Settings
from app.db import Base, create_engine_and_sessionmaker
from app.main import create_app
from app.security import FieldCipher
from app.tms.client import TMSClient
from app.tms.ingest import ingest_ndr_event
from tests.fake_tms import FakeTMSState, create_fake_tms_app


def _clk() -> Clock:
    return Clock(now_fn=lambda: datetime(2026, 12, 24, 9, 0, tzinfo=UTC))


async def test_ops_queue_takeover_simulator_metrics_and_brand_config() -> None:
    fake_state = FakeTMSState()
    fake_state.seed_sample_ndr("DLVOPS01")
    fake_state.ndrs["DLVOPS01"]["brand"] = "Wakefit"
    fake_state.seed_sample_ndr("DLVOPS02")
    fake_state.ndrs["DLVOPS02"]["reason_code"] = "COD_NOT_READY"
    fake_state.ndrs["DLVOPS02"]["brand"] = "boAt"
    fake_app, st = create_fake_tms_app(fake_state)

    engine, sm = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    clk = _clk()
    cipher = FieldCipher("test-ops")
    tms_client = TMSClient(
        base_url="http://fake-tms",
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    app = create_app(
        settings=Settings(
            tms_api_key="ops-key",  # pragma: allowlist secret
            app_encryption_key="test-ops",  # pragma: allowlist secret
            enable_eval_hooks=True,
            require_confirmation_in_eval=False,
        ),
        engine=engine,
        session_maker=sm,
        tms_client=tms_client,
        llm_client=FakeLLMClient(),
        clock=clk,
        enable_background_worker=False,
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with sm() as session:
            for awb in ("DLVOPS01", "DLVOPS02"):
                await ingest_ndr_event(
                    session,
                    api_key="ops-key",  # pragma: allowlist secret
                    raw_ndr=fake_state.ndrs[awb],
                    cipher=cipher,
                    clock=clk,
                    source="test",
                )
            await session.commit()

        with TestClient(app) as tc:
            # 1. Queue list + brand filter
            q_all = tc.get("/api/ops/shipments").json()
            assert q_all["total"] == 2
            q_wake = tc.get("/api/ops/shipments?brand=Wakefit").json()
            assert q_wake["total"] == 1
            assert "9876543210" not in str(q_wake)

            # 2. Takeover pauses AI agent immediately
            tk = tc.post("/api/ops/shipments/DLVOPS01/takeover", json={"agent_name": "Fatima"})
            assert tk.status_code == 200
            chat1 = tc.post("/api/chat/shipments/DLVOPS01/start").json()
            cid1 = chat1["conversation_id"]
            r_paused = tc.post(
                f"/api/chat/conversations/{cid1}/messages",
                json={"text": "Tomorrow morning please"},
            ).json()
            assert r_paused["messages"] == []
            assert len([b for b in st.bookings if b["awb"] == "DLVOPS01"]) == 0

            # Manual ops reply works while taken over
            rep = tc.post(
                "/api/ops/shipments/DLVOPS01/reply",
                json={"text": "Hi, Fatima here from Dellivery desk.", "agent_name": "Fatima"},
            )
            assert rep.status_code == 200

            # Handback resumes agent
            hb = tc.post("/api/ops/shipments/DLVOPS01/handback")
            assert hb.status_code == 200
            r_resumed = tc.post(
                f"/api/chat/conversations/{cid1}/messages",
                json={"text": "Tomorrow morning please"},
            ).json()
            assert len(r_resumed["messages"]) == 1
            assert len([b for b in st.bookings if b["awb"] == "DLVOPS01"]) == 1

            # 3. Detail view & replay proof
            detail = tc.get("/api/ops/shipments/DLVOPS01").json()
            assert len(detail["outbox"]) == 1
            outbox_id = detail["outbox"][0]["id"]
            replay = tc.post(f"/api/ops/outbox/{outbox_id}/replay").json()
            assert replay["ok"] is True
            assert len([b for b in st.bookings if b["awb"] == "DLVOPS01"]) == 1

            # 4. Brand config disables prepaid for boAt at runtime
            upd = tc.put(
                "/api/brands/boAt",
                json={
                    "tone": "formal",
                    "allow_prepaid": False,
                    "allow_address_update": True,
                    "languages": ["en", "hi"],
                    "sender_name": "boAt Logistics",
                },
            )
            assert upd.status_code == 200
            chat2 = tc.post("/api/chat/shipments/DLVOPS02/start").json()
            r_prepaid = tc.post(
                f"/api/chat/conversations/{chat2['conversation_id']}/messages",
                json={"text": "Switch to prepaid please"},
            ).json()
            assert "isn't enabled" in r_prepaid["messages"][0].lower()

            # 5. Metrics & TMS health endpoints
            metrics = tc.get("/api/ops/metrics").json()
            assert metrics["rescued_count"] == 1
            health = tc.get("/api/ops/tms/health").json()
            assert health["outbox_counts"]["done"] == 1
    finally:
        await tms_client.close()
        await engine.dispose()
