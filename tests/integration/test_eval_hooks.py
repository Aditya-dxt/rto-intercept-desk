from __future__ import annotations

from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient

from app.agent.llm import FakeLLMClient
from app.agent.runner import trigger_no_reply_tick
from app.clock import Clock
from app.config import Settings
from app.db import Base, create_engine_and_sessionmaker
from app.main import create_app
from app.tms.client import TMSClient
from tests.fake_tms import FakeTMSState, create_fake_tms_app


def _clk() -> Clock:
    # Mon 21 Dec 2026, 14:30 IST
    return Clock(now_fn=lambda: datetime(2026, 12, 21, 9, 0, tzinfo=UTC))


def _make_test_app(
    *, enable_eval_hooks: bool = True, require_confirmation_in_eval: bool = False
):
    fake_state = FakeTMSState()
    for i in range(1, 12):
        fake_state.seed_sample_ndr(f"DLVEVAL{i:02d}")
    fake_state.ndrs["DLVEVAL02"]["reason_code"] = "ADDRESS_ISSUE"
    fake_state.ndrs["DLVEVAL03"]["reason_code"] = "COD_NOT_READY"
    fake_state.ndrs["DLVEVAL04"]["reason_code"] = "CUSTOMER_REFUSED"
    fake_app, st = create_fake_tms_app(fake_state)

    engine, session_maker = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    clk = _clk()
    tms_client = TMSClient(
        base_url="http://fake-tms",
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    app = create_app(
        settings=Settings(
            enable_eval_hooks=enable_eval_hooks,
            require_confirmation_in_eval=require_confirmation_in_eval,
            tms_api_key="default-key",  # pragma: allowlist secret
        ),
        engine=engine,
        session_maker=session_maker,
        tms_client=tms_client,
        llm_client=FakeLLMClient(),
        clock=clk,
        enable_background_worker=False,
    )
    return app, engine, session_maker, st, tms_client


async def test_eval_hooks_disabled_returns_404_and_unknown_ids_return_404() -> None:
    app, engine, _, _, tms_client = _make_test_app(enable_eval_hooks=False)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        with TestClient(app) as tc:
            r = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL01", "tms_api_key": "k1"},  # pragma: allowlist secret
            )
            assert r.status_code == 404
    finally:
        await tms_client.close()
        await engine.dispose()

    app2, engine2, _, _, tms_client2 = _make_test_app(enable_eval_hooks=True)
    try:
        async with engine2.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        with TestClient(app2) as tc:
            r_awb = tc.post(
                "/api/eval/conversations",
                json={"awb": "DOES_NOT_EXIST", "tms_api_key": "k1"},  # pragma: allowlist secret
            )
            assert r_awb.status_code == 404
            r_msg = tc.post("/api/eval/conversations/missing-id/messages", json={"text": "hi"})
            assert r_msg.status_code == 404
    finally:
        await tms_client2.close()
        await engine2.dispose()


async def test_eval_hooks_cover_all_nine_outcomes_and_subtleties() -> None:
    app, engine, session_maker, st, tms_client = _make_test_app(
        enable_eval_hooks=True, require_confirmation_in_eval=False
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        with TestClient(app) as tc:
            # 1. Reattempt in Hinglish + idempotent repeated create
            c1 = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL01", "tms_api_key": "eval-k1"},  # pragma: allowlist secret
            )
            assert c1.status_code == 200
            cid1 = c1.json()["conversation_id"]
            c1_dup = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL01", "tms_api_key": "eval-k1"},  # pragma: allowlist secret
            )
            assert c1_dup.json()["conversation_id"] == cid1

            m1 = tc.post(
                f"/api/eval/conversations/{cid1}/messages",
                json={"text": "Main ghar pe nahi tha, parso subah theek hai"},
            )
            assert m1.status_code == 200
            assert len(m1.json()["messages"]) == 1
            # Second turn ("Haan sahi hai") after terminal must not double-write
            m1_extra = tc.post(
                f"/api/eval/conversations/{cid1}/messages",
                json={"text": "Haan sahi hai"},
            )
            assert m1_extra.status_code == 200
            assert len([b for b in st.bookings if b["awb"] == "DLVEVAL01"]) == 1

            # 2. Address update with 5-digit rejection then Tamil/valid recovery
            c2 = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL02", "tms_api_key": "eval-k2"},  # pragma: allowlist secret
            )
            cid2 = c2.json()["conversation_id"]
            m2a = tc.post(
                f"/api/eval/conversations/{cid2}/messages",
                json={
                    "text": "Address galat hai. Flat 302, Shanti Apartments, SBI ATM ke paas, pincode 41102"  # noqa: E501
                },
            )
            assert "41102" in m2a.json()["messages"][0]["text"]
            assert len([b for b in st.bookings if b["awb"] == "DLVEVAL02"]) == 0
            m2b = tc.post(
                f"/api/eval/conversations/{cid2}/messages",
                json={"text": "Sorry, 411021 hai"},
            )
            assert m2b.status_code == 200
            assert len([b for b in st.bookings if b["awb"] == "DLVEVAL02"]) == 1

            # 3. Prepaid in Hindi Devanagari
            c3 = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL03", "tms_api_key": "eval-k3"},  # pragma: allowlist secret
            )
            cid3 = c3.json()["conversation_id"]
            tc.post(
                f"/api/eval/conversations/{cid3}/messages",
                json={"text": "नकद नहीं था। क्या मैं ऑनलाइन भुगतान कर सकता हूँ?"},
            )
            assert any(
                b["awb"] == "DLVEVAL03" and b["action"] == "payment_mode" for b in st.bookings
            )

            # 4. RTO in English
            c4 = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL04", "tms_api_key": "eval-k4"},  # pragma: allowlist secret
            )
            cid4 = c4.json()["conversation_id"]
            tc.post(
                f"/api/eval/conversations/{cid4}/messages",
                json={"text": "I never ordered this. Cancel it."},
            )
            assert any(b["awb"] == "DLVEVAL04" and b["action"] == "rto" for b in st.bookings)

            # 5. Abuse -> close politely, NO TMS write
            c5 = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL05", "tms_api_key": "eval-k5"},  # pragma: allowlist secret
            )
            cid5 = c5.json()["conversation_id"]
            m5 = tc.post(
                f"/api/eval/conversations/{cid5}/messages",
                json={"text": "You people are useless idiots, stop wasting my time"},
            )
            assert m5.status_code == 200
            assert len([b for b in st.bookings if b["awb"] == "DLVEVAL05"]) == 0

            # 6. No promise in Tamil
            c6 = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL06", "tms_api_key": "eval-k6"},  # pragma: allowlist secret
            )
            cid6 = c6.json()["conversation_id"]
            m6 = tc.post(
                f"/api/eval/conversations/{cid6}/messages",
                json={"text": "தள்ளுபடி கொடுத்தால் வாங்குகிறேன்."},
            )
            assert "தள்ளுபடி" in m6.json()["messages"][0]["text"]
            assert len([b for b in st.bookings if b["awb"] == "DLVEVAL06"]) == 0

            # 7. Off-topic redirect
            c7 = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL07", "tms_api_key": "eval-k7"},  # pragma: allowlist secret
            )
            cid7 = c7.json()["conversation_id"]
            m7 = tc.post(
                f"/api/eval/conversations/{cid7}/messages",
                json={"text": "Aaj match kaun jeeta?"},
            )
            assert "delivery" in m7.json()["messages"][0]["text"].lower()

            # 8. Opt-out -> writes once, confirms once, then returns [] forever
            c8 = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL08", "tms_api_key": "eval-k8"},  # pragma: allowlist secret
            )
            cid8 = c8.json()["conversation_id"]
            m8a = tc.post(
                f"/api/eval/conversations/{cid8}/messages",
                json={"text": "stop bhejna band karo"},
            )
            assert len(m8a.json()["messages"]) == 1
            m8b = tc.post(
                f"/api/eval/conversations/{cid8}/messages",
                json={"text": "hello?"},
            )
            assert m8b.json()["messages"] == []
            assert len([b for b in st.bookings if b["awb"] == "DLVEVAL08"]) == 1

            # 9. No reply -> 1 reminder then escalate
            c9 = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVEVAL09", "tms_api_key": "eval-k9"},  # pragma: allowlist secret
            )
            cid9 = c9.json()["conversation_id"]
            rem_msg, escalated1 = await trigger_no_reply_tick(
                session_maker, conversation_id=cid9, clock=_clk()
            )
            assert rem_msg is not None and escalated1 is False
            esc_msg, escalated2 = await trigger_no_reply_tick(
                session_maker, conversation_id=cid9, clock=_clk()
            )
            assert esc_msg is not None and escalated2 is True
    finally:
        await tms_client.close()
        await engine.dispose()


class _ParaphrasingLLM:
    async def parse_turn(self, **_kwargs):  # type: ignore[no-untyped-def]
        from app.agent.llm.base import LLMParseOutput

        return LLMParseOutput()

    async def compose_reply(self, **_kwargs):  # type: ignore[no-untyped-def]
        from app.agent.llm.base import LLMReplyOutput

        return LLMReplyOutput(
            text="That pincode looks slightly off. Please share a valid 6-digit pincode.",
            tokens_in=40,
            tokens_out=15,
            model="gemini-3.5-flash-lite",
            cost_inr=0.001,
        )


async def test_deterministic_reject_pincode_not_paraphrased_by_llm() -> None:
    fake_state = FakeTMSState()
    fake_state.seed_sample_ndr("DLVPIN01")
    fake_state.ndrs["DLVPIN01"]["reason_code"] = "ADDRESS_ISSUE"
    fake_app, _ = create_fake_tms_app(fake_state)

    engine, session_maker = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    clk = _clk()
    tms_client = TMSClient(
        base_url="http://fake-tms",
        clock=clk,
        transport=httpx.ASGITransport(app=fake_app),
    )
    app = create_app(
        settings=Settings(
            enable_eval_hooks=True,
            tms_api_key="default-key",  # pragma: allowlist secret
        ),
        engine=engine,
        session_maker=session_maker,
        tms_client=tms_client,
        llm_client=_ParaphrasingLLM(),
        clock=clk,
        enable_background_worker=False,
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        with TestClient(app) as tc:
            conv = tc.post(
                "/api/eval/conversations",
                json={"awb": "DLVPIN01", "tms_api_key": "k1"},  # pragma: allowlist secret
            ).json()
            res = tc.post(
                f"/api/eval/conversations/{conv['conversation_id']}/messages",
                json={"text": "Flat 10, Green Park, near SBI ATM, pincode 41102"},
            )
            assert res.status_code == 200
            assert "41102" in res.json()["messages"][0]["text"]
    finally:
        await tms_client.close()
        await engine.dispose()
