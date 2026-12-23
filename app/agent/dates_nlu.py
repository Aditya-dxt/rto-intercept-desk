from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from app.clock import Clock, default_clock
from app.tms.dates import InvalidReattemptError, next_valid_slot_dates, validate_reattempt_date

# Slot start hours in IST; same-day slots already underway are rejected.
SLOT_CUTOFF_HOUR_IST = {
    "morning": 12,
    "afternoon": 16,
    "evening": 20,
}

WEEKDAY_NAMES: dict[str, int] = {
    "monday": 0,
    "mon": 0,
    "somvar": 0,
    "somwar": 0,
    "सोमवार": 0,
    "திங்கள்": 0,
    "tuesday": 1,
    "tue": 1,
    "mangalvar": 1,
    "mangalwar": 1,
    "मंगलवार": 1,
    "செவ்வாய்": 1,
    "wednesday": 2,
    "wed": 2,
    "budhvar": 2,
    "budhwar": 2,
    "बुधवार": 2,
    "புதன்": 2,
    "thursday": 3,
    "thu": 3,
    "guruvar": 3,
    "brihaspativar": 3,
    "गुरुवार": 3,
    "வியாழன்": 3,
    "friday": 4,
    "fri": 4,
    "shukravar": 4,
    "shukrawar": 4,
    "शुक्रवार": 4,
    "வெள்ளி": 4,
    "saturday": 5,
    "sat": 5,
    "shanivar": 5,
    "shaniwar": 5,
    "शनिवार": 5,
    "சனி": 5,
    "sunday": 6,
    "sun": 6,
    "ravivar": 6,
    "raviwar": 6,
    "itvaar": 6,
    "रविवार": 6,
    "இத்வார்": 6,
    "ஞாயிறு": 6,
    "ஞாயிற்றுக்கிழமை": 6,
}

_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_DAYS_AHEAD_RE = re.compile(r"\b(?:in\s+)?(\d+)\s*(?:days?|din|दिन)\b", re.IGNORECASE)
_TA_DAYS_RE = re.compile(r"(\d+)\s*நாட்கள்")


@dataclass(frozen=True)
class DateResolution:
    resolved_date: date | None
    day_offset: int | None
    valid: bool
    error_reason: str | None = None
    suggested_dates: tuple[date, ...] = ()


@dataclass(frozen=True)
class SlotResolution:
    slot: str | None
    valid: bool
    error_reason: str | None = None


def extract_slot(text: str) -> str | None:
    lower = text.lower()
    if any(
        tok in lower
        for tok in ("morning", "subah", "subha", "savere", "mrng", "सुबह", "सवेरे", "காலை")
    ):
        return "morning"
    if any(
        tok in lower
        for tok in ("afternoon", "dopahar", "dopehar", "दोपहर", "மதியம்", "பிற்பகல்")
    ):
        return "afternoon"
    if any(tok in lower for tok in ("evening", "shaam", "sham", "evng", "शाम", "மாலை")):
        return "evening"
    return None


def validate_slot_for_date(
    slot: str | None,
    target_date: date | None,
    clock: Clock = default_clock,
) -> SlotResolution:
    if slot is None:
        return SlotResolution(slot=None, valid=False, error_reason="missing_slot")
    norm = slot.strip().lower()
    if norm not in SLOT_CUTOFF_HOUR_IST:
        return SlotResolution(slot=None, valid=False, error_reason="invalid_slot")

    if target_date is not None and target_date == clock.today_ist():
        now = clock.now_ist()
        if now.hour >= SLOT_CUTOFF_HOUR_IST[norm]:
            return SlotResolution(slot=norm, valid=False, error_reason="slot_already_started")
    return SlotResolution(slot=norm, valid=True)


def _extract_raw_offset_or_date(text: str, today: date) -> tuple[date | None, int | None]:
    lower = text.lower()

    iso_match = _ISO_DATE_RE.search(lower)
    if iso_match:
        try:
            d = date.fromisoformat(iso_match.group(1))
            return d, (d - today).days
        except ValueError:
            pass

    # Check multi-word phrases before single words (Tamil/English/Hinglish/Hindi).
    if "நாளை மறுநாள்" in text or "day after tomorrow" in lower:
        return today + timedelta(days=2), 2
    if any(tok in lower for tok in ("parso", "parson", "परसों", "परसो")):
        return today + timedelta(days=2), 2
    if any(tok in lower for tok in ("tomorrow", "tmrw", "kal", "कल", "நாளை")):
        return today + timedelta(days=1), 1
    if any(tok in lower for tok in ("today", "aaj", "आज", "இன்று")):
        return today, 0

    m_days = _DAYS_AHEAD_RE.search(lower) or _TA_DAYS_RE.search(text)
    if m_days:
        offset = int(m_days.group(1))
        return today + timedelta(days=offset), offset

    for name, wd in WEEKDAY_NAMES.items():
        if (name.isascii() and re.search(rf"\b{re.escape(name)}\b", lower)) or (
            not name.isascii() and name in text
        ):
            delta = (wd - today.weekday()) % 7
            if delta == 0 and "next" in lower:
                delta = 7
            return today + timedelta(days=delta), delta

    return None, None


def resolve_relative_day(
    text: str,
    *,
    relative_day_hint: int | None = None,
    weekday_hint: str | None = None,
    clock: Clock = default_clock,
) -> DateResolution:
    """Resolve English, Hinglish, Hindi, or Tamil day expressions against IST today."""
    today = clock.today_ist()
    suggestions = tuple(next_valid_slot_dates(clock))

    candidate, offset = _extract_raw_offset_or_date(text, today)
    if candidate is None and relative_day_hint is not None:
        offset = relative_day_hint
        candidate = today + timedelta(days=offset)
    if candidate is None and weekday_hint:
        candidate, offset = _extract_raw_offset_or_date(weekday_hint, today)

    if candidate is None:
        return DateResolution(
            resolved_date=None,
            day_offset=None,
            valid=False,
            error_reason="missing_date",
            suggested_dates=suggestions,
        )

    try:
        valid_date = validate_reattempt_date(candidate, clock=clock)
        return DateResolution(
            resolved_date=valid_date,
            day_offset=offset,
            valid=True,
            suggested_dates=suggestions,
        )
    except InvalidReattemptError as exc:
        msg = str(exc).lower()
        if "sunday" in msg:
            reason = "sunday"
        elif "past" in msg:
            reason = "past_date"
        else:
            reason = "out_of_window"
        return DateResolution(
            resolved_date=candidate,
            day_offset=offset,
            valid=False,
            error_reason=reason,
            suggested_dates=suggestions,
        )
