from __future__ import annotations

from datetime import UTC, datetime

import httpx

from app.agent.llm import FakeLLMClient
from app.clock import Clock
from app.config import Settings
from app.db import Base, create_engine_and_sessionmaker
from app.main import create_app
from app.tms.client import TMSClient
from scripts.live_smoke_test import run_live_smoke
from tests.fake_tms import FakeTMSState, create_fake_tms_app


async def test_live_smoke_script_passes_against_fake_tms() -> None:
    fake_state = FakeTMSState()
    reasons = [
        ("DLVSMK1", "CUSTOMER_NOT_REACHABLE"),
        ("DLVSMK2", "ADDRESS_ISSUE"),
        ("DLVSMK3", "COD_NOT_READY"),
        ("DLVSMK4", "CUSTOMER_REFUSED"),
        ("DLVSMK5", "FUTURE_DELIVERY_REQUESTED"),
    ]
    for awb, rc in reasons:
        fake_state.seed_sample_ndr(awb)
        fake_state.ndrs[awb]["reason_code"] = rc
    fake_app, _ = create_fake_tms_app(fake_state)

    @fake_app.post("/v1/sandbox/tenants")
    async def create_tenant() -> dict[str, str]:
        return {"tenant_id": "t-smoke", "api_key": "smoke-key"}  # pragma: allowlist secret

    engine, sm = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    clk = Clock(now_fn=lambda: datetime(2026, 12, 24, 9, 0, tzinfo=UTC))
    tms_client = TMSClient(
        base_url="http://fake-tms",
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    app = create_app(
        settings=Settings(
            tms_api_key="smoke-key",  # pragma: allowlist secret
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

        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://app"
            ) as ac,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=fake_app), base_url="http://fake-tms"
            ) as tc,
        ):
            report = await run_live_smoke(
                app_base_url="http://app",
                tms_base_url="http://fake-tms",
                app_client=ac,
                tms_client=tc,
            )
            assert report["ok"] is True
            assert len(report["checks"]) >= 4
    finally:
        await tms_client.close()
        await engine.dispose()
