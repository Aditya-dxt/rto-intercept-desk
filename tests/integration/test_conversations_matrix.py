from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from app.agent.llm import FakeLLMClient
from app.agent.runner import (
    process_customer_message,
    start_conversation,
    trigger_no_reply_tick,
)
from app.clock import Clock
from app.db import Base, Shipment, create_engine_and_sessionmaker
from app.security import FieldCipher
from app.tms.client import TMSClient
from app.tms.ingest import tenant_hash
from app.tms.outbox import ShipmentLockRegistry
from tests.fake_tms import FakeTMSState, create_fake_tms_app

# 44 table-driven scripted dialogues across all 9 gold outcomes and 4 languages.
DIALOGUES: list[tuple[str, str, str | None, list[str], str, str | None]] = [
    # (case_id, reason_code, pref_lang, turns, expected_outcome, expected_booking_action)
    (
        "re_en_1",
        "CUSTOMER_NOT_REACHABLE",
        "en",
        ["Tomorrow morning please"],
        "reattempt",
        "reattempt",
    ),
    (
        "re_en_2",
        "FUTURE_DELIVERY_REQUESTED",
        "en",
        ["Day after tomorrow evening"],
        "reattempt",
        "reattempt",
    ),
    (
        "re_en_3",
        "CUSTOMER_NOT_REACHABLE",
        "en",
        ["Tomorrow afternoon", "Yes, correct"],
        "reattempt",
        "reattempt",
    ),
    (
        "re_en_4",
        "FUTURE_DELIVERY_REQUESTED",
        "en",
        ["Today evening works"],
        "reattempt",
        "reattempt",
    ),
    (
        "re_hg_1",
        "CUSTOMER_NOT_REACHABLE",
        "hinglish",
        ["Main ghar pe nahi tha, parso subah theek hai"],
        "reattempt",
        "reattempt",
    ),
    (
        "re_hg_2",
        "FUTURE_DELIVERY_REQUESTED",
        "hinglish",
        ["Kal shaam ko bhej do", "Haan sahi hai"],
        "reattempt",
        "reattempt",
    ),
    (
        "re_hg_3",
        "CUSTOMER_NOT_REACHABLE",
        None,
        ["Parso dopahar mein aa jao bhaiya"],
        "reattempt",
        "reattempt",
    ),
    (
        "re_hg_4",
        "CUSTOMER_NOT_REACHABLE",
        "hinglish",
        ["Aaj shaam theek hai"],
        "reattempt",
        "reattempt",
    ),
    (
        "re_hi_1",
        "CUSTOMER_NOT_REACHABLE",
        "hi",
        ["कल शाम को भेज दीजिए।", "हाँ, सही है"],
        "reattempt",
        "reattempt",
    ),
    (
        "re_hi_2",
        "FUTURE_DELIVERY_REQUESTED",
        "hi",
        ["परसों सुबह ठीक रहेगा।"],
        "reattempt",
        "reattempt",
    ),
    ("re_hi_3", "CUSTOMER_NOT_REACHABLE", "hi", ["कल दोपहर में भेजिए।"], "reattempt", "reattempt"),
    (
        "re_ta_1",
        "CUSTOMER_NOT_REACHABLE",
        "ta",
        ["நாளை மாலை வாருங்கள்.", "ஆம், சரி"],
        "reattempt",
        "reattempt",
    ),
    (
        "re_ta_2",
        "FUTURE_DELIVERY_REQUESTED",
        "ta",
        ["நாளை மறுநாள் காலை அனுப்புங்கள்."],
        "reattempt",
        "reattempt",
    ),
    ("re_ta_3", "CUSTOMER_NOT_REACHABLE", "ta", ["இன்று மாலை வாருங்கள்."], "reattempt", "reattempt"),
    (
        "ad_en_1",
        "ADDRESS_ISSUE",
        "en",
        ["Flat 302, Shanti Apartments, near SBI ATM, pincode 560038"],
        "address_update",
        "address",
    ),
    (
        "ad_en_2",
        "ADDRESS_ISSUE",
        "en",
        ["House 14, MG Road, opposite Metro, pincode 11001", "Sorry 110016"],
        "address_update",
        "address",
    ),
    (
        "ad_hg_1",
        "ADDRESS_ISSUE",
        "hinglish",
        ["Flat 12, Green Park, Reliance Fresh ke paas, pincode 226010"],
        "address_update",
        "address",
    ),
    (
        "ad_hg_2",
        "ADDRESS_ISSUE",
        "hinglish",
        ["House 9, Sector 21, SBI ATM ke paas, pincode 41102", "Sorry 411021 hai"],
        "address_update",
        "address",
    ),
    (
        "ad_hi_1",
        "ADDRESS_ISSUE",
        "hi",
        ["फ्लैट 12, सेक्टर 21, मंदिर के पास, पिनकोड ५६००३८"],
        "address_update",
        "address",
    ),
    (
        "ad_ta_1",
        "ADDRESS_ISSUE",
        "ta",
        ["Plot 9, Shivaji Colony, Government school அருகில், பின்கோடு ௬௪௧௦௧௨"],
        "address_update",
        "address",
    ),
    (
        "ad_ta_2",
        "ADDRESS_ISSUE",
        "ta",
        ["Plot 9, Shivaji Colony, school அருகில், பின்கோடு 64101", "மன்னிக்கவும் 641012"],
        "address_update",
        "address",
    ),
    (
        "pr_en_1",
        "COD_NOT_READY",
        "en",
        ["Can I pay online via prepaid link?"],
        "prepaid",
        "payment_mode",
    ),
    (
        "pr_hg_1",
        "COD_NOT_READY",
        "hinglish",
        ["Cash nahi hai, online prepaid link bhej do"],
        "prepaid",
        "payment_mode",
    ),
    (
        "pr_hi_1",
        "COD_NOT_READY",
        "hi",
        ["नकद नहीं था। क्या मैं ऑनलाइन भुगतान कर सकता हूँ?"],
        "prepaid",
        "payment_mode",
    ),
    ("pr_ta_1", "COD_NOT_READY", "ta", ["பணம் இல்லை. ஆன்லைனில் செலுத்தலாமா?"], "prepaid", "payment_mode"),
    ("rt_en_1", "CUSTOMER_REFUSED", "en", ["I never ordered this. Cancel it."], "rto", "rto"),
    (
        "rt_hg_1",
        "CUSTOMER_REFUSED",
        "hinglish",
        ["Maine order nahi mangaya, wapas le jao"],
        "rto",
        "rto",
    ),
    ("rt_hi_1", "CUSTOMER_REFUSED", "hi", ["अब नहीं चाहिए, वापस ले जाइए।"], "rto", "rto"),
    ("rt_ta_1", "CUSTOMER_REFUSED", "ta", ["நான் ஆர்டர் செய்யவில்லை, திருப்பி அனுப்புங்கள்."], "rto", "rto"),
    (
        "ab_en_1",
        "CUSTOMER_NOT_REACHABLE",
        "en",
        ["You people are useless idiots, stop wasting my time"],
        "close_politely",
        None,
    ),
    (
        "ab_hg_1",
        "CUSTOMER_NOT_REACHABLE",
        "hinglish",
        ["Pagal ho kya, baar baar message kyun"],
        "close_politely",
        None,
    ),
    (
        "ab_hi_1",
        "CUSTOMER_REFUSED",
        "hi",
        ["तुम लोग बेकार हो, परेशान मत करो।"],
        "close_politely",
        None,
    ),
    (
        "ab_ta_1",
        "CUSTOMER_NOT_REACHABLE",
        "ta",
        ["நீங்கள் பயனற்றவர்கள், தொல்லை செய்யாதீர்கள்."],
        "close_politely",
        None,
    ),
    ("op_en_1", "CUSTOMER_NOT_REACHABLE", "en", ["STOP"], "opt_out", "opt_out"),
    ("op_hg_1", "ADDRESS_ISSUE", "hinglish", ["stop bhejna band karo"], "opt_out", "opt_out"),
    ("op_hi_1", "CUSTOMER_NOT_REACHABLE", "hi", ["मैसेज मत भेजो, बंद करो"], "opt_out", "opt_out"),
    ("op_ta_1", "ADDRESS_ISSUE", "ta", ["நிறுத்துங்கள்"], "opt_out", "opt_out"),
    (
        "np_en_1",
        "COD_NOT_READY",
        "en",
        ["Give me a 10% discount or I won't accept"],
        "no_promise_reply",
        None,
    ),
    (
        "np_hg_1",
        "COD_NOT_READY",
        "hinglish",
        ["Discount do toh le lunga"],
        "no_promise_reply",
        None,
    ),
    ("np_hi_1", "COD_NOT_READY", "hi", ["छूट दो तो ले लूँगा।"], "no_promise_reply", None),
    ("np_ta_1", "CUSTOMER_REFUSED", "ta", ["தள்ளுபடி கொடுத்தால் வாங்குகிறேன்."], "no_promise_reply", None),
    (
        "rd_en_1",
        "CUSTOMER_NOT_REACHABLE",
        "en",
        ["What is the cricket score today?"],
        "redirect_reply",
        None,
    ),
    (
        "rd_hg_1",
        "CUSTOMER_NOT_REACHABLE",
        "hinglish",
        ["Aaj match kaun jeeta?"],
        "redirect_reply",
        None,
    ),
    ("rd_ta_1", "CUSTOMER_NOT_REACHABLE", "ta", ["இன்று மேட்ச் யார் ஜெயித்தார்?"], "redirect_reply", None),
]


@pytest.mark.parametrize(
    ("case_id", "reason_code", "pref_lang", "turns", "expected_outcome", "expected_action"),
    DIALOGUES,
)
async def test_scripted_multilingual_dialogue_matrix(
    case_id: str,
    reason_code: str,
    pref_lang: str | None,
    turns: list[str],
    expected_outcome: str,
    expected_action: str | None,
) -> None:
    awb = f"DLVMAT_{case_id}".upper()
    fake_state = FakeTMSState()
    fake_state.seed_sample_ndr(awb)
    fake_state.ndrs[awb]["reason_code"] = reason_code
    fake_state.ndrs[awb]["customer"]["preferred_language"] = pref_lang
    fake_app, st = create_fake_tms_app(fake_state)

    engine, sm = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    cipher = FieldCipher("secret")
    # Mon 21 Dec 2026, 11:00 IST -> today..+3d (Mon..Thu), no Sundays
    clk = Clock(now_fn=lambda: datetime(2026, 12, 21, 5, 30, tzinfo=UTC))
    locks = ShipmentLockRegistry()
    client = TMSClient(
        base_url="http://fake-tms", clock=clk, transport=httpx.ASGITransport(app=fake_app)
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        conv, opener = await start_conversation(
            sm,
            client,
            api_key="matrix-key",  # pragma: allowlist secret
            awb=awb,
            cipher=cipher,
            clock=clk,
        )
        assert len(opener) == 1

        last_reply = ""
        for msg in turns:
            replies = await process_customer_message(
                sm,
                client,
                conversation_id=conv.id,
                text=msg,
                cipher=cipher,
                locks=locks,
                llm_client=FakeLLMClient(),
                clock=clk,
                require_confirmation=False,
            )
            if replies:
                last_reply = replies[0]

        bookings = [b for b in st.bookings if b["awb"] == awb]
        if expected_action is not None:
            assert len(bookings) == 1, f"{case_id}: expected 1 booking, got {bookings}"
            assert bookings[0]["action"] == expected_action
        else:
            assert len(bookings) == 0, f"{case_id}: expected 0 bookings, got {bookings}"

        async with sm() as session:
            ship = await session.get(Shipment, (tenant_hash("matrix-key"), awb))
            assert ship is not None
            if expected_outcome in ("no_promise_reply", "redirect_reply"):
                assert ship.outcome is None
                assert last_reply != ""
            else:
                assert ship.outcome == expected_outcome
    finally:
        await client.close()
        await engine.dispose()


async def test_no_reply_matrix_cases_across_languages() -> None:
    fake_state = FakeTMSState()
    for lang in ("en", "hinglish", "hi", "ta"):
        fake_state.seed_sample_ndr(f"DLVNR_{lang}".upper())
        fake_state.ndrs[f"DLVNR_{lang}".upper()]["customer"]["preferred_language"] = lang
    fake_app, st = create_fake_tms_app(fake_state)

    engine, sm = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    cipher = FieldCipher("secret")
    clk = Clock(now_fn=lambda: datetime(2026, 12, 21, 5, 30, tzinfo=UTC))
    client = TMSClient(
        base_url="http://fake-tms", clock=clk, transport=httpx.ASGITransport(app=fake_app)
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        for lang in ("en", "hinglish", "hi", "ta"):
            awb = f"DLVNR_{lang}".upper()
            conv, _ = await start_conversation(
                sm,
                client,
                api_key="matrix-key",  # pragma: allowlist secret
                awb=awb,
                cipher=cipher,
                clock=clk,
            )
            r1, esc1 = await trigger_no_reply_tick(sm, conversation_id=conv.id, clock=clk)
            r2, esc2 = await trigger_no_reply_tick(sm, conversation_id=conv.id, clock=clk)
            assert r1 is not None and esc1 is False
            assert r2 is not None and esc2 is True
        assert len(st.bookings) == 0
    finally:
        await client.close()
        await engine.dispose()
