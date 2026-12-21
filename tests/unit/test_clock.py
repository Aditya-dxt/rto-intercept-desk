from datetime import UTC, datetime

from app.clock import IST, Clock


def test_clock_converts_utc_to_ist_across_midnight() -> None:
    # 18:45 UTC on Saturday is 00:15 IST on Sunday.
    utc_dt = datetime(2026, 12, 26, 18, 45, tzinfo=UTC)
    clk = Clock(now_fn=lambda: utc_dt)
    ist_dt = clk.now_ist()
    assert ist_dt.tzinfo == IST
    assert ist_dt.year == 2026
    assert ist_dt.month == 12
    assert ist_dt.day == 27
    assert ist_dt.hour == 0
    assert ist_dt.minute == 15
    assert clk.today_ist().isoformat() == "2026-12-27"


def test_clock_attaches_ist_when_naive_injected() -> None:
    naive = datetime(2026, 12, 21, 23, 30)
    clk = Clock(now_fn=lambda: naive)
    assert clk.now_ist().tzinfo == IST
    assert clk.today_ist().isoformat() == "2026-12-21"
