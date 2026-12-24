from __future__ import annotations

import base64
import hashlib
import logging
import re
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?([6-9]\d{9})(?!\d)")
BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)
SENSITIVE_KEYS = frozenset(
    {
        "phone",
        "phone_raw",
        "mobile",
        "line1",
        "address",
        "address_line1",
        "api_key",
        "tms_api_key",
        "authorization",
    }
)


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 10:
        tail = digits[-10:]
        return f"{tail[:2]}******{tail[-2:]}"
    if len(digits) >= 4:
        return f"{digits[0]}***{digits[-1]}"
    return "****"


def mask_text(text: str) -> str:
    masked = PHONE_RE.sub(lambda m: mask_phone(m.group(1)), text)
    return BEARER_RE.sub(r"\1[REDACTED]", masked)


def mask(value: Any) -> Any:
    """Recursively mask PII (phones, addresses, keys) before LLM prompts or logs."""
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, list):
        return [mask(item) for item in value]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            kl = str(k).lower()
            if kl in {"phone", "phone_raw", "mobile"} and isinstance(v, str):
                out[k] = mask_phone(v)
            elif kl in {"line1", "address_line1"} and isinstance(v, str):
                out[k] = "[MASKED_ADDRESS]"
            elif kl in {"api_key", "tms_api_key", "authorization"}:
                out[k] = "[REDACTED]"
            elif kl == "address" and isinstance(v, dict):
                out[k] = {
                    ak: ("[MASKED_ADDRESS]" if str(ak).lower() == "line1" else mask(av))
                    for ak, av in v.items()
                }
            else:
                out[k] = mask(v)
        return out
    return value


class FieldCipher:
    """Encrypts raw phone numbers and tenant keys at rest in Postgres."""

    def __init__(self, secret: str = "") -> None:
        if secret:
            digest = hashlib.sha256(secret.encode("utf-8")).digest()
            key = base64.urlsafe_b64encode(digest)
        else:
            key = Fernet.generate_key()
        self._fernet = Fernet(key)

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            return ""
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        if not token:
            return ""
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except InvalidToken:
            return ""


class PIIMaskingFilter(logging.Filter):
    """Masks phone numbers and Bearer tokens in all application log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_text(record.msg)
        else:
            record.msg = mask(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = mask(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(mask(a) for a in record.args)
        return True


def install_log_masking(logger_name: str = "") -> PIIMaskingFilter:
    target = logging.getLogger(logger_name)
    for existing in target.filters:
        if isinstance(existing, PIIMaskingFilter):
            return existing
    flt = PIIMaskingFilter()
    target.addFilter(flt)
    return flt
