from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


class Clock:
    """Single source of truth for current IST time across the application."""

    def __init__(self, now_fn: Callable[[], datetime] | None = None) -> None:
        self._now_fn = now_fn

    def now_ist(self) -> datetime:
        if self._now_fn is not None:
            dt = self._now_fn()
            if dt.tzinfo is None:
                return dt.replace(tzinfo=IST)
            return dt.astimezone(IST)
        return datetime.now(IST)

    def today_ist(self) -> date:
        return self.now_ist().date()


default_clock = Clock()


def now_ist() -> datetime:
    return default_clock.now_ist()


def today_ist() -> date:
    return default_clock.today_ist()
