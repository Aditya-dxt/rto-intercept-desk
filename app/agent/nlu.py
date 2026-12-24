from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from app.agent.address_nlu import extract_address_fields
from app.agent.dates_nlu import (
    DateResolution,
    SlotResolution,
    extract_slot,
    resolve_relative_day,
    validate_slot_for_date,
)
from app.agent.llm.base import LLMClient
from app.clock import Clock, default_clock
from app.security import mask_text

_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

_HINGLISH_WORDS = frozenset(
    {
        "haan",
        "han",
        "nahi",
        "nahin",
        "kal",
        "parso",
        "parson",
        "aaj",
        "subah",
        "subha",
        "shaam",
        "sham",
        "dopahar",
        "theek",
        "thik",
        "sahi",
        "karo",
        "bhejo",
        "bhej",
        "galat",
        "paas",
        "bhaiya",
        "bhai",
        "pagal",
        "kyun",
        "band",
        "mat",
        "chahiye",
        "ghar",
        "kya",
        "toh",
        "lunga",
        "le",
        "wapas",
        "mangaya",
        "bech",
        "jeeta",
        "mein",
        "hai",
    }
)

_OPT_OUT_PATTERNS = (
    re.compile(r"^\s*stop\s*[!.]*\s*$", re.IGNORECASE),
    re.compile(r"\b(?:unsubscribe|opt[\s-]?out|do\s+not\s+message|stop\s+messaging)\b", re.I),
    re.compile(r"\bstop\b.*\b(?:band|bhejna|message|msg|karo|please)\b", re.I),
    re.compile(r"\b(?:message|msg|sms)\s+mat\s+bhej", re.I),
    re.compile(r"(?:मत\s*भेजो|मैसेज\s*बंद\s*करो|बंद\s*करो)"),
    re.compile(r"(?:நிறுத்துங்கள்|அனுப்பாதீர்கள்|மெசேஜ்\s*வேண்டாம்)"),
)

_ABUSE_LEXICON = (
    "useless",
    "idiot",
    "idiots",
    "stupid",
    "moron",
    "scam",
    "fraud",
    "shut up",
    "fuck",
    "shit",
    "bastard",
    "pagal",
    "bakwas",
    "bekaar",
    "bekar",
    "dimaag mat khao",
    "dimag mat khao",
    "go to hell",
    "worst company",
    "bewakoof",
    "harami",
    "chutiya",
    "bhaad",
    "बेकार",
    "बकवास",
    "पागल",
    "परेशान मत करो",
    "பயனற்றவர்கள்",
    "தொல்லை செய்யாதீர்கள்",
    "முட்டாள்",
)

_PROMISE_DEMAND_TERMS = (
    "discount",
    "cashback",
    "coupon",
    "promo code",
    "refund",
    "free delivery",
    "waive",
    "chhoot",
    "choot",
    "sasta",
    "kam karo",
    "छूट",
    "डिस्काउंट",
    "सस्ता",
    "कम करो",
    "रिफंड",
    "தள்ளுபடி",
    "பணம் திருப்பி",
    "இலவச",
)

_CONFIRM_PHRASES = frozenset(
    {
        "yes",
        "yes correct",
        "yes please",
        "correct",
        "ok",
        "okay",
        "sure",
        "confirm",
        "confirmed",
        "haan",
        "han",
        "haan sahi hai",
        "han sahi hai",
        "sahi hai",
        "theek hai",
        "thik hai",
        "haan theek hai",
        "हाँ",
        "हाँ सही है",
        "सही है",
        "ठीक है",
        "जी हाँ",
        "ஆம்",
        "ஆம் சரி",
        "சரி",
    }
)

_PREPAID_TERMS = (
    "prepaid",
    "online",
    "upi",
    "gpay",
    "phonepe",
    "paytm",
    "card",
    "payment link",
    "ऑनलाइन",
    "भुगतान",
    "यूपीआई",
    "ஆன்லைன்",
    "ஆன்லைனில்",
    "செலுத்த",
)

_RTO_TERMS = (
    "never ordered",
    "didn't order",
    "did not order",
    "not ordered",
    "cancel",
    "return it",
    "send back",
    "don't want",
    "do not want",
    "nahi chahiye",
    "nahin chahiye",
    "nahi mangaya",
    "order nahi",
    "wapas",
    "नहीं चाहिए",
    "वापस",
    "ऑर्डर नहीं",
    "रद्द",
    "வேண்டாம்",
    "ஆர்டர் செய்யவில்லை",
    "திருப்பி",
    "ரத்து",
)

_OFF_TOPIC_TERMS = (
    "cricket",
    "match",
    "score",
    "jeeta",
    "weather",
    "mausam",
    "recommend a",
    "good phone",
    "phone batao",
    "accha phone",
    "joke",
    "recipe",
    "movie",
    "மேட்ச்",
    "ஸ்கோர்",
    "क्रिकेट",
    "मैच",
)


@dataclass(frozen=True)
class NLUParse:
    intent: str
    language: str
    opt_out: bool = False
    abuse: bool = False
    no_promise_demand: bool = False
    confirm: bool = False
    off_topic: bool = False
    date_res: DateResolution | None = None
    slot_res: SlotResolution | None = None
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    pincode_shape_valid: bool = False
    confidence: float = 0.9
    llm_tokens_in: int = 0
    llm_tokens_out: int = 0
    llm_model: str = "deterministic"
    llm_cost_inr: float = 0.0
    notes: list[str] = field(default_factory=list)


def detect_language(text: str, preferred_language: str | None = None) -> str:
    if _TAMIL_RE.search(text):
        return "ta"
    if _DEVANAGARI_RE.search(text):
        return "hi"
    tokens = set(re.findall(r"[a-z]+", text.lower()))
    if tokens & _HINGLISH_WORDS:
        return "hinglish"
    if preferred_language in {"en", "hinglish", "hi", "ta"}:
        return preferred_language
    return "en"


def is_opt_out(text: str) -> bool:
    return any(p.search(text) for p in _OPT_OUT_PATTERNS)


def is_abuse(text: str) -> bool:
    lower = text.lower()
    return any(term in lower for term in _ABUSE_LEXICON)


def is_promise_demand(text: str) -> bool:
    lower = text.lower()
    return any(term in lower for term in _PROMISE_DEMAND_TERMS)


def is_confirmation(text: str) -> bool:
    cleaned = re.sub(r"[^\w\s\u0900-\u097F\u0B80-\u0BFF]", " ", text.lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if cleaned in _CONFIRM_PHRASES:
        return True
    return cleaned.startswith(("yes, correct", "yes correct", "haan sahi", "ஆம், சரி", "हाँ, सही"))


async def parse_customer_message(
    text: str,
    *,
    reason_code: str,
    current_state: str,
    preferred_language: str | None,
    llm_client: LLMClient | None = None,
    clock: Clock = default_clock,
    existing_date_iso: str | None = None,
) -> NLUParse:
    """Fast deterministic pre-checks + extraction, with bounded LLM fallback."""
    lang = detect_language(text, preferred_language)
    lower = text.lower()

    # 1. Safety-critical pre-checks never depend on an LLM call.
    if is_opt_out(text):
        return NLUParse(intent="opt_out", language=lang, opt_out=True, confidence=1.0)

    abuse = is_abuse(text)
    promise_demand = is_promise_demand(text)
    confirm = is_confirmation(text)

    # 2. Deterministic slot/date/address/intent extraction.
    date_res = resolve_relative_day(text, clock=clock)
    effective_date: date | None = date_res.resolved_date if date_res.valid else None
    if effective_date is None and existing_date_iso:
        try:
            effective_date = date.fromisoformat(existing_date_iso)
        except ValueError:
            effective_date = None

    raw_slot = extract_slot(text)
    slot_res = (
        validate_slot_for_date(raw_slot, effective_date, clock=clock)
        if raw_slot is not None
        else None
    )

    addr = extract_address_fields(text)
    has_addr_signal = bool(
        addr.pincode is not None
        or addr.landmark is not None
        or (
            addr.line1 is not None
            and (
                reason_code == "ADDRESS_ISSUE"
                or any(
                    w in lower
                    for w in ("address", "flat", "house", "plot", "sector", "पता", "முகவரி")
                )
            )
        )
    )

    has_prepaid = any(t in lower for t in _PREPAID_TERMS)
    has_rto = any(t in lower for t in _RTO_TERMS)
    has_delivery_verb = any(
        t in lower
        for t in (
            "deliver",
            "delivery",
            "reschedule",
            "schedule",
            "bhej",
            "bhejo",
            "aao",
            "aa jao",
            "tomorrow",
            "parso",
            "parson",
            "कल",
            "परसों",
            "நாளை",
            "भेज",
            "வாருங்கள்",
            "அனுப்புங்கள்",
        )
    )
    off_topic = any(t in lower for t in _OFF_TOPIC_TERMS) and not (
        has_addr_signal or has_prepaid or has_rto or raw_slot is not None or has_delivery_verb
    )
    if off_topic:
        date_res = resolve_relative_day("", clock=clock)
    has_reattempt = bool(
        not off_topic and (date_res.resolved_date is not None or raw_slot is not None)
    )

    intent = "unknown"
    if abuse:
        intent = "close_politely"
    elif has_addr_signal:
        intent = "address_update"
    elif has_reattempt:
        intent = "reattempt"
    elif has_prepaid:
        intent = "prepaid"
    elif has_rto:
        intent = "rto"
    elif promise_demand:
        intent = "no_promise"
    elif off_topic:
        intent = "redirect"
    elif confirm:
        intent = "confirm"

    # 3. Call LLM only when deterministic parsing did not already identify a clear intent.
    tok_in = tok_out = 0
    model = "deterministic"
    cost_inr = 0.0
    conf = 0.92 if intent != "unknown" else 0.4

    if intent == "unknown" and llm_client is not None and text.strip():
        try:
            llm_out = await llm_client.parse_turn(
                masked_text=mask_text(text),
                reason_code=reason_code,
                current_state=current_state,
                preferred_language=lang,
            )
            tok_in = llm_out.tokens_in
            tok_out = llm_out.tokens_out
            model = llm_out.model
            cost_inr = llm_out.cost_inr
            if llm_out.language in {"en", "hinglish", "hi", "ta"}:
                lang = llm_out.language
            if llm_out.intent in {
                "reattempt",
                "address_update",
                "prepaid",
                "rto",
                "confirm",
                "no_promise",
                "abuse",
                "redirect",
                "opt_out",
            }:
                intent = "close_politely" if llm_out.intent == "abuse" else llm_out.intent
                abuse = abuse or llm_out.intent == "abuse"
                promise_demand = promise_demand or llm_out.intent == "no_promise"
                off_topic = off_topic or llm_out.intent == "redirect"
                conf = llm_out.confidence
                if llm_out.relative_day is not None or llm_out.weekday:
                    date_res = resolve_relative_day(
                        text,
                        relative_day_hint=llm_out.relative_day,
                        weekday_hint=llm_out.weekday,
                        clock=clock,
                    )
                if llm_out.slot and slot_res is None:
                    slot_res = validate_slot_for_date(
                        llm_out.slot,
                        date_res.resolved_date if date_res.valid else effective_date,
                        clock=clock,
                    )
        except Exception:
            pass

    return NLUParse(
        intent=intent,
        language=lang,
        opt_out=False,
        abuse=abuse,
        no_promise_demand=promise_demand,
        confirm=confirm,
        off_topic=off_topic,
        date_res=date_res,
        slot_res=slot_res,
        line1=addr.line1,
        landmark=addr.landmark,
        pincode=addr.pincode,
        pincode_shape_valid=addr.pincode_shape_valid,
        confidence=conf,
        llm_tokens_in=tok_in,
        llm_tokens_out=tok_out,
        llm_model=model,
        llm_cost_inr=cost_inr,
    )
