from datetime import date, datetime, timezone

from app.agent.dates_nlu import extract_slot, resolve_relative_day, validate_slot_for_date
from app.clock import Clock


def _mon_afternoon_clock() -> Clock:
    # Mon 21 Dec 2026, 14:30 IST (09:00 UTC)
    return Clock(now_fn=lambda: datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc))


def test_resolve_relative_day_across_all_four_languages() -> None:
    clk = _mon_afternoon_clock()

    assert resolve_relative_day("Deliver day after tomorrow", clock=clk).resolved_date == date(
        2026, 12, 23
    )
    assert resolve_relative_day("parso subah theek hai", clock=clk).resolved_date == date(
        2026, 12, 23
    )
    assert resolve_relative_day("परसों शाम में आ जाइए", clock=clk).resolved_date == date(
        2026, 12, 23
    )
    assert resolve_relative_day("कल शाम को भेज दीजिए", clock=clk).resolved_date == date(
        2026, 12, 22
    )
    assert resolve_relative_day("நாளை மாலை வாருங்கள்", clock=clk).resolved_date == date(
        2026, 12, 22
    )
    assert resolve_relative_day(
        "நாளை மறுநாள் மாலை அனுப்புங்கள்", clock=clk
    ).resolved_date == date(2026, 12, 23)


def test_rejects_sunday_and_out_of_window_with_suggestions() -> None:
    # Fri 25 Dec 2026, 12:00 IST -> Sun 27 Dec is +2 days, must reject.
    clk = Clock(now_fn=lambda: datetime(2026, 12, 25, 6, 30, tzinfo=timezone.utc))
    res = resolve_relative_day("Sunday morning please", clock=clk)
    assert res.valid is False
    assert res.error_reason == "sunday"
    assert date(2026, 12, 27) not in res.suggested_dates
    assert date(2026, 12, 26) in res.suggested_dates

    far = resolve_relative_day("in 5 days", clock=clk)
    assert far.valid is False
    assert far.error_reason == "out_of_window"


def test_same_day_slot_rejection_and_multilingual_slots() -> None:
    clk = _mon_afternoon_clock()  # 14:30 IST
    assert extract_slot("सुबह आ जाओ") == "morning"
    assert extract_slot("மதியம் வாருங்கள்") == "afternoon"
    assert extract_slot("shaam ko bhej do") == "evening"

    past_slot = validate_slot_for_date("morning", date(2026, 12, 21), clock=clk)
    assert past_slot.valid is False
    assert past_slot.error_reason == "slot_already_started"

    ok_slot = validate_slot_for_date("evening", date(2026, 12, 21), clock=clk)
    assert ok_slot.valid is True
