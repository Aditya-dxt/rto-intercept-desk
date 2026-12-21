from __future__ import annotations

from datetime import date, timedelta

from app.clock import Clock, default_clock

VALID_SLOTS = frozenset({"morning", "afternoon", "evening"})


class InvalidReattemptError(ValueError):
    """Raised when a re-attempt date or slot violates TMS scheduling rules."""


def validate_reattempt_date(target_date: date, clock: Clock = default_clock) -> date:
    today = clock.today_ist()
    max_date = today + timedelta(days=3)
    if target_date < today:
        raise InvalidReattemptError(
            f"Date {target_date.isoformat()} is in the past (IST today is {today.isoformat()})."
        )
    if target_date > max_date:
        raise InvalidReattemptError(
            f"Date {target_date.isoformat()} is beyond +3 days IST (max {max_date.isoformat()})."
        )
    if target_date.weekday() == 6:
        raise InvalidReattemptError(
            f"Date {target_date.isoformat()} is a Sunday; deliveries are not scheduled on Sundays."
        )
    return target_date


def next_valid_slot_dates(clock: Clock = default_clock) -> list[date]:
    today = clock.today_ist()
    candidates = [today + timedelta(days=offset) for offset in range(0, 4)]
    return [d for d in candidates if d.weekday() != 6]


def validate_slot(slot: str) -> str:
    normalized = slot.strip().lower()
    if normalized not in VALID_SLOTS:
        raise InvalidReattemptError(
            f"Invalid slot '{slot}'. Choose morning, afternoon, or evening."
        )
    return normalized
