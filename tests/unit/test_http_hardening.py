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
from tests.fake_tms import FakeTMSState, create_fake_tms_app


async def test_security_headers_body_limit_and_chat_ip_rate_limit() -> None:
    fake_app, _ = create_fake_tms_app(FakeTMSState())
    engine, sm = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    clk = Clock(now_fn=lambda: datetime(2026, 12, 25, 9, 0, tzinfo=UTC))
    tms_client = TMSClient(
        base_url="http://fake-tms",
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    app = create_app(
        settings=Settings(enable_eval_hooks=True),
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
            hz = tc.get("/healthz")
            assert hz.status_code == 200
            assert hz.headers["X-Content-Type-Options"] == "nosniff"
            assert hz.headers["X-Frame-Options"] == "DENY"

            oversized = tc.post(
                "/api/eval/conversations/id1/messages",
                content=b'{"text":"' + b"x" * 70_000 + b'"}',
                headers={"Content-Type": "application/json"},
            )
            assert oversized.status_code == 413

            last_status = 0
            for _ in range(62):
                r = tc.post("/api/chat/conversations/missing/messages", json={"text": "hi"})
                last_status = r.status_code
                if last_status == 429:
                    break
            assert last_status == 429
    finally:
        await tms_client.close()
        await engine.dispose()
