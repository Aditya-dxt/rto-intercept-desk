from __future__ import annotations

import re
from dataclasses import dataclass

# Devanagari (०-९) and Tamil (௦-௯) digit maps.
_DIGIT_TRANSLATION = str.maketrans("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯", "01234567890123456789")

_PINCODE_LABEL_RE = re.compile(
    r"(?:pincode|pin\s*code|pin|पिनकोड|पिन|பின்கோடு|பின்)[\s:\-]*(\d{4,7})",
    re.IGNORECASE,
)
_STANDALONE_PIN_RE = re.compile(r"(?<!\d)(\d{5,6})(?!\d)")
_LANDMARK_EN_RE = re.compile(
    r"(?:near|landmark|opp\.?|opposite|behind|beside)\s+([^,\.\n]+)",
    re.IGNORECASE,
)
_LANDMARK_HI_RE = re.compile(
    r"([^,\.\n]+?)\s+(?:ke\s+paas|ke\s+samne|के\s+पास|के\s+सामने)",
    re.IGNORECASE,
)
_LANDMARK_TA_RE = re.compile(r"([^,\.\n]+?)\s+(?:அருகில்|பக்கத்தில்)")

_HOUSE_LINE_RE = re.compile(
    r"((?:flat|house|h\.?\s*no\.?|plot|bldg|building|block|sector|room|door|no\.|"
    r"फ्लैट|मकान|हाउस|[A-Z]-\d+)"
    r"[^,\n]*(?:,\s*[^,\n]+){0,3})",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AddressExtraction:
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    pincode_shape_valid: bool = False


def normalize_digits(text: str) -> str:
    return text.translate(_DIGIT_TRANSLATION)


def extract_pincode_candidate(text: str) -> str | None:
    normalized = normalize_digits(text)
    labeled = _PINCODE_LABEL_RE.search(normalized)
    if labeled:
        return labeled.group(1)

    # Prefer 6-digit tokens; otherwise return a 5-digit candidate so bad pincodes are rejected.
    matches = _STANDALONE_PIN_RE.findall(normalized)
    for m in matches:
        if len(m) == 6:
            return m
    if matches:
        return matches[0]
    return None


def _strip_preamble(text: str) -> str:
    return re.sub(
        r"^(?:the\s+address\s+is\s+wrong\.?|address\s+galat\s+hai\.?|"
        r"house\s+no\.?\s+is\s+missing\.?\s*(?:full\s+address\s*:\s*)?|"
        r"ghar\s+ka\s+number\s+missing\s+tha\.?|मुகவரி\s+தவறு\.?|முகவரி\s+தவறு\.?|"
        r"पता\s+गलत\s+है\.?|मेरा\s+पता\s+है\.?|"
        r"sorry[, ]*|maaf\s+kijiye[, ]*|मன்னிக்கவும்[, ]*|மன்னிக்கவும்[, ]*)\s*",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    )


def _clean_segment(seg: str) -> str:
    cleaned = _strip_preamble(seg)
    cleaned = re.sub(r"\b(?:hai|h|please)\s*$", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip(" ,.-")


def extract_address_fields(text: str) -> AddressExtraction:
    """Extract line1, landmark, and pincode candidate from English/Hinglish/Hindi/Tamil."""
    normalized = _strip_preamble(normalize_digits(text))
    pincode = extract_pincode_candidate(normalized)
    pin_valid = bool(pincode and len(pincode) == 6 and pincode.isdigit())

    landmark: str | None = None
    for pat in (_LANDMARK_EN_RE, _LANDMARK_HI_RE, _LANDMARK_TA_RE):
        m = pat.search(normalized)
        if m:
            candidate = _clean_segment(m.group(1))
            # Strip leading "ke paas" / pincode fragments if matched loosely
            candidate = re.sub(r"^(?:near|landmark|is)\s+", "", candidate, flags=re.IGNORECASE)
            if candidate and not candidate.isdigit():
                landmark = candidate
                break

    line1: str | None = None
    # Remove trailing landmark and pincode clauses to isolate house/street line1 cleanly.
    stripped = _PINCODE_LABEL_RE.sub("", normalized)
    stripped = _STANDALONE_PIN_RE.sub("", stripped)
    for pat in (_LANDMARK_EN_RE, _LANDMARK_HI_RE, _LANDMARK_TA_RE):
        stripped = pat.sub("", stripped)

    m_house = _HOUSE_LINE_RE.search(stripped)
    has_addr_cue = bool(
        pincode is not None
        or landmark is not None
        or re.search(
            r"\b(?:address|flat|house|plot|sector|lane|street|road|colony|nagar|apt|apartments)\b"
            r"|पता|मुகவரி|முகவரி",
            normalized,
            re.IGNORECASE,
        )
    )
    if m_house:
        candidate_line = _clean_segment(m_house.group(1))
        if len(candidate_line) >= 5:
            line1 = candidate_line
    elif has_addr_cue:
        parts = [_clean_segment(p) for p in stripped.split(",")]
        parts = [
            p
            for p in parts
            if (len(p) >= 6 or any(ch.isdigit() for ch in p)) and not p.isdigit()
        ]
        if parts:
            line1 = ", ".join(parts[:3])

    return AddressExtraction(
        line1=line1,
        landmark=landmark,
        pincode=pincode,
        pincode_shape_valid=pin_valid,
    )
