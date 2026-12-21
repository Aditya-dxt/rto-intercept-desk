from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(params: dict[str, Any]) -> str:
    return json.dumps(params, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def build_idempotency_key(
    tenant_fingerprint: str,
    awb: str,
    action: str,
    params: dict[str, Any],
) -> str:
    """Deterministic key so retries never double-book while new params mint a new key."""
    payload = f"{tenant_fingerprint}|{awb}|{action}|{canonical_json(params)}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
    return f"{action}-{digest}"
