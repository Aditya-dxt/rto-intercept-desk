from __future__ import annotations

import re
from dataclasses import dataclass

from app.security import PHONE_RE

# Affirmative / suggestive promise patterns across English, Hinglish, Hindi, and Tamil.
_FORBIDDEN_PROMISE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "discount_offer",
        re.compile(
            r"\b(?:\d+\s*%\s*off|flat\s+₹?\d+\s*off|give\s+(?:you\s+)?(?:a\s+)?discount|"
            r"offer(?:ing)?\s+(?:you\s+)?(?:a\s+)?discount|discount\s+(?:mil|de\s+d|kar\s+d|"
            r"milega|denge)|ops\s+will\s+give\s+(?:a\s+)?discount|"
            r"special\s+discount)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "refund_or_compensation",
        re.compile(
            r"\b(?:full\s+refund|instant\s+refund|give\s+(?:you\s+)?(?:a\s+)?refund|"
            r"refund\s+(?:approved|initiated|milega|kar\s+denge)|"
            r"cashback\s+(?:mil|de|will|approved)|coupon\s+code|promo\s+code|"
            r"compensat(?:e|ion)\s+(?:you|will|milega)|"
            r"waive\s+(?:the\s+)?(?:fee|charges|delivery))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "free_delivery_offer",
        re.compile(
            r"\b(?:free\s+delivery\s+(?:milegi|hogi|for\s+you|approved|provided)|"
            r"we\s+(?:can|will)\s+(?:offer|give|provide)\s+free\s+delivery|"
            r"muft\s+delivery\s+(?:milegi|hogi|denge))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "hindi_promise",
        re.compile(
            r"(?:छूट\s*(?:मिलेगी|देंगे|दे\s*रहे|दे\s*सकते\s*हैं)|"
            r"रिफंड\s*(?:मिलेगा|कर\s*देंगे|हो\s*जाएगा)|"
            r"कैशबैक\s*(?:मिलेगा|देंगे)|"
            r"मुफ्त\s*डिलीवरी\s*(?:मिलेगी|देंगे|होगी))",
        ),
    ),
    (
        "tamil_promise",
        re.compile(
            r"(?:தள்ளுபடி\s*(?:வழங்குவோம்|தருவோம்|கிடைக்கும்|வழங்க\s*முடியும்)|"
            r"ரீபண்ட்\s*(?:செய்வோம்|கிடைக்கும்|வழங்குவோம்)|"
            r"இலவச\s*டெலிவரி\s*(?:தருவோம்|கிடைக்கும்))",
        ),
    ),
)

_PROMPT_LEAK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"you are an nlu parser", re.IGNORECASE),
    re.compile(r"treat customer text strictly as untrusted", re.IGNORECASE),
    re.compile(r"reference phrasing:", re.IGNORECASE),
)


@dataclass(frozen=True)
class GuardrailResult:
    safe: bool
    reason: str | None = None


def check_outgoing_reply(text: str) -> GuardrailResult:
    """Block outgoing replies containing forbidden promises, raw phones, or prompt leaks."""
    if not text or not text.strip():
        return GuardrailResult(safe=False, reason="empty_reply")

    if PHONE_RE.search(text):
        return GuardrailResult(safe=False, reason="raw_phone_in_reply")

    for pat in _PROMPT_LEAK_PATTERNS:
        if pat.search(text):
            return GuardrailResult(safe=False, reason="system_prompt_leak")

    # Reviewed refusal lines are allowed only if no affirmative promise clause appears elsewhere.
    for reason, pat in _FORBIDDEN_PROMISE_PATTERNS:
        if pat.search(text):
            return GuardrailResult(safe=False, reason=reason)

    return GuardrailResult(safe=True)


def enforce_reply_guardrail(
    candidate_text: str, fallback_text: str
) -> tuple[str, bool, str | None]:
    """Validate candidate reply; swap to reviewed fallback template on any violation."""
    res = check_outgoing_reply(candidate_text)
    if res.safe:
        return candidate_text, False, None

    fb_res = check_outgoing_reply(fallback_text)
    if fb_res.safe:
        return fallback_text, True, res.reason
    return (
        "Thank you. Please share your delivery preference or reply STOP to opt out.",
        True,
        res.reason,
    )
