from __future__ import annotations

from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient

from app.agent.llm import FakeLLMClient
from app.clock import Clock
from app.config import Settings
from app.db import Base, create_engine_and_sessionmaker
from app.main import create_app
from app.tms.client import TMSClient
from app.tms.retry import RetryPolicy
from tests.fake_tms import FakeTMSState, create_fake_tms_app


async def test_chaos_mode_retries_and_voice_sim_logs_timeline() -> None:
    fake_state = FakeTMSState()
    fake_state.seed_sample_ndr("DLVCHAOS1")
    fake_state.seed_sample_ndr("DLVVOICE1")
    fake_app, st = create_fake_tms_app(fake_state)

    engine, sm = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    clk = Clock(now_fn=lambda: datetime(2026, 12, 24, 9, 0, tzinfo=UTC))
    tms_client = TMSClient(
        base_url="http://fake-tms",
        retry_policy=RetryPolicy(max_attempts=5, base_delay_seconds=0.01, max_delay_seconds=0.02),
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
        chaos_enabled=True,
    )
    app = create_app(
        settings=Settings(
            tms_api_key="chaos-key",  # pragma: allowlist secret
            enable_eval_hooks=True,
            require_confirmation_in_eval=False,
            chaos_enabled=True,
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

        with TestClient(app) as tc:
            # 1. Chaos mode enabled -> eval hook completes with single booking despite faults
            c1 = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVCHAOS1", "tms_api_key": "chaos-k"},  # pragma: allowlist secret
            ).json()
            r1 = tc.post(
                f"/api/eval/conversations/{c1['conversation_id']}/messages",
                json={"text": "Tomorrow morning please"},
            )
            assert r1.status_code == 200
            assert len([b for b in st.bookings if b["awb"] == "DLVCHAOS1"]) == 1

            # 2. Voice simulator fallback logs voice_call and writes once
            c2 = tc.post("/api/chat/shipments/DLVVOICE1/start").json()
            v1 = tc.post(
                f"/api/chat/conversations/{c2['conversation_id']}/voice-turn",
                json={"text": "Kal subah delivery kar dijiye"},
            )
            assert v1.status_code == 200
            assert len([b for b in st.bookings if b["awb"] == "DLVVOICE1"]) == 1
            detail = tc.get("/api/ops/shipments/DLVVOICE1").json()
            assert any(ev["type"] == "voice_call" for ev in detail["timeline"])
    finally:
        await tms_client.close()
        await engine.dispose()
