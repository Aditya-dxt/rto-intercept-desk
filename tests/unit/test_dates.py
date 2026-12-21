from datetime import UTC, date, datetime

import pytest

from app.clock import Clock
from app.tms.dates import (
    InvalidReattemptError,
    next_valid_slot_dates,
    validate_reattempt_date,
    validate_slot,
)


def test_date_validator_enforces_ist_window_and_no_sundays() -> None:
    # Mon 21 Dec 2026, 23:30 IST -> 18:00 UTC
    clk = Clock(now_fn=lambda: datetime(2026, 12, 21, 18, 0, tzinfo=UTC))
    assert validate_reattempt_date(date(2026, 12, 21), clk) == date(2026, 12, 21)
    assert validate_reattempt_date(date(2026, 12, 24), clk) == date(2026, 12, 24)

    with pytest.raises(InvalidReattemptError):
        validate_reattempt_date(date(2026, 12, 20), clk)
    with pytest.raises(InvalidReattemptError):
        validate_reattempt_date(date(2026, 12, 25), clk)


def test_date_validator_rejects_sunday_around_midnight_ist() -> None:
    # Sat 26 Dec 2026, 18:45 UTC is Sun 27 Dec 2026, 00:15 IST.
    clk = Clock(now_fn=lambda: datetime(2026, 12, 26, 18, 45, tzinfo=UTC))
    with pytest.raises(InvalidReattemptError, match="Sunday"):
        validate_reattempt_date(date(2026, 12, 27), clk)
    valid = next_valid_slot_dates(clk)
    assert date(2026, 12, 27) not in valid
    assert valid[0] == date(2026, 12, 28)


def test_slot_validator() -> None:
    assert validate_slot(" Morning ") == "morning"
    with pytest.raises(InvalidReattemptError):
        validate_slot("midnight")
