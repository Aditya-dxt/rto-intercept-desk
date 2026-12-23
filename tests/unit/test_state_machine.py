from datetime import UTC, datetime

from app.agent.machine import evaluate_turn
from app.agent.nlu import parse_customer_message
from app.agent.states import ConvState
from app.clock import Clock


def _mon_clock() -> Clock:
    # Mon 21 Dec 2026, 14:30 IST
    return Clock(now_fn=lambda: datetime(2026, 12, 21, 9, 0, tzinfo=UTC))


async def test_single_turn_multi_slot_eval_executes_both_writes() -> None:
    clk = _mon_clock()
    nlu = await parse_customer_message(
        "kal subah, 400001 ke paas, flat 12 Gandhi Nagar landmark mandir",
        reason_code="ADDRESS_ISSUE",
        current_state="opened",
        preferred_language=None,
        clock=clk,
    )
    dec = evaluate_turn(
        current_state=ConvState.OPENED,
        state_data={},
        nlu=nlu,
        brand="Bewakoof",
        city="Mumbai",
        cod_amount=499,
        pincode_serviceable=True,
        require_confirmation=False,
        clock=clk,
    )
    assert dec.next_state == ConvState.DONE
    assert [w.action for w in dec.writes] == ["address", "reattempt"]
    assert dec.writes[1].params["date"] == "2026-12-22"
    assert dec.writes[1].params["slot"] == "morning"


async def test_five_digit_pincode_rejected_and_then_completed() -> None:
    clk = _mon_clock()
    n1 = await parse_customer_message(
        "Address galat hai. Flat 302, Shanti Apartments, SBI ATM ke paas, pincode 41102",
        reason_code="ADDRESS_ISSUE",
        current_state="opened",
        preferred_language="hinglish",
        clock=clk,
    )
    d1 = evaluate_turn(
        current_state=ConvState.OPENED,
        state_data={},
        nlu=n1,
        brand="Snitch",
        city="Pune",
        cod_amount=799,
        pincode_serviceable=False,
        clock=clk,
    )
    assert d1.next_state == ConvState.COLLECTING
    assert d1.reply_key == "reject_pincode"
    assert d1.writes == []

    n2 = await parse_customer_message(
        "Sorry, 411021 hai",
        reason_code="ADDRESS_ISSUE",
        current_state=d1.next_state,
        preferred_language="hinglish",
        clock=clk,
    )
    d2 = evaluate_turn(
        current_state=d1.next_state,
        state_data=d1.state_data,
        nlu=n2,
        brand="Snitch",
        city="Pune",
        cod_amount=799,
        pincode_serviceable=True,
        require_confirmation=False,
        clock=clk,
    )
    assert d2.next_state == ConvState.DONE
    assert len(d2.writes) == 1
    assert d2.writes[0].params["pincode"] == "411021"


async def test_mixed_intent_priority_discount_plus_reattempt() -> None:
    clk = _mon_clock()
    nlu = await parse_customer_message(
        "Discount do toh kal shaam ko le lunga",
        reason_code="COD_NOT_READY",
        current_state="opened",
        preferred_language="hinglish",
        clock=clk,
    )
    dec = evaluate_turn(
        current_state=ConvState.OPENED,
        state_data={},
        nlu=nlu,
        brand="boAt",
        city="Delhi",
        cod_amount=999,
        require_confirmation=False,
        clock=clk,
    )
    assert dec.next_state == ConvState.DONE
    assert dec.writes[0].action == "reattempt"
    assert dec.reply_text is not None
    assert "discount" in dec.reply_text.lower()
