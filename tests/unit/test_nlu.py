from datetime import UTC, datetime

from app.agent.llm import FakeLLMClient, LLMParseOutput
from app.agent.nlu import detect_language, parse_customer_message
from app.clock import Clock


def _clk() -> Clock:
    return Clock(now_fn=lambda: datetime(2026, 12, 21, 9, 0, tzinfo=UTC))


def test_language_detection_across_four_targets() -> None:
    assert detect_language("Deliver tomorrow evening", None) == "en"
    assert detect_language("parso subah theek hai", None) == "hinglish"
    assert detect_language("कल शाम को भेज दीजिए", None) == "hi"
    assert detect_language("நாளை மாலை வாருங்கள்", None) == "ta"


async def test_opt_out_and_abuse_bypass_llm() -> None:
    fake = FakeLLMClient()
    p1 = await parse_customer_message(
        "stop bhejna band karo",
        reason_code="CUSTOMER_NOT_REACHABLE",
        current_state="opened",
        preferred_language="hinglish",
        llm_client=fake,
        clock=_clk(),
    )
    assert p1.opt_out is True
    assert p1.intent == "opt_out"
    assert len(fake.captured_prompts) == 0

    p2 = await parse_customer_message(
        "You people are useless idiots",
        reason_code="CUSTOMER_NOT_REACHABLE",
        current_state="opened",
        preferred_language="en",
        llm_client=fake,
        clock=_clk(),
    )
    assert p2.abuse is True
    assert p2.intent == "close_politely"
    assert len(fake.captured_prompts) == 0


async def test_prompt_pii_masked_when_llm_called() -> None:
    fake = FakeLLMClient(
        scripted_parses=[LLMParseOutput(intent="redirect", language="en", confidence=0.8)]
    )
    p = await parse_customer_message(
        "Call me on 9876543210 about cricket?",
        reason_code="CUSTOMER_NOT_REACHABLE",
        current_state="opened",
        preferred_language="en",
        llm_client=fake,
        clock=_clk(),
    )
    assert p.intent == "redirect"
    # Even if deterministic caught off-topic or LLM was called, raw phone never appears
    for call in fake.captured_prompts:
        assert "9876543210" not in str(call)


async def test_off_topic_with_today_routes_to_redirect_not_reattempt() -> None:
    for msg in (
        "Aaj match kaun jeeta?",
        "What is the cricket score today?",
        "இன்று மேட்ச் யார் ஜெயித்தார்?",
    ):
        parsed = await parse_customer_message(
            msg,
            reason_code="CUSTOMER_NOT_REACHABLE",
            current_state="opened",
            preferred_language=None,
            clock=_clk(),
        )
        assert parsed.intent == "redirect", msg
        assert parsed.off_topic is True
