from __future__ import annotations

import random
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from app.clock import Clock, default_clock
from app.tms.dates import validate_reattempt_date, validate_slot
from app.tms.idempotency import build_idempotency_key
from app.tms.ratelimit import BucketRegistry, key_fingerprint
from app.tms.retry import RetryPolicy, run_with_retry

PINCODE_RE = re.compile(r"^\d{6}$")


class PincodeNotServiceableError(ValueError):
    def __init__(self, pincode: str, detail: str = "Pincode is invalid or not serviceable") -> None:
        super().__init__(detail)
        self.pincode = pincode


@dataclass
class _PincodeCacheEntry:
    serviceable: bool
    payload: dict[str, Any]
    expires_at: float


class TMSClient:
    """Single gateway to the Dellivery TMS API with rate limits, retries, and idempotency."""

    def __init__(
        self,
        base_url: str,
        buckets: BucketRegistry | None = None,
        retry_policy: RetryPolicy | None = None,
        timeout_seconds: float = 8.0,
        clock: Clock = default_clock,
        transport: httpx.AsyncBaseTransport | None = None,
        pincode_cache_ttl_seconds: float = 300.0,
        monotonic_fn: Callable[[], float] = time.monotonic,
        chaos_enabled: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.buckets = buckets or BucketRegistry()
        self.retry_policy = retry_policy or RetryPolicy()
        self.clock = clock
        self.pincode_cache_ttl_seconds = pincode_cache_ttl_seconds
        self.monotonic_fn = monotonic_fn
        self.chaos_enabled = chaos_enabled
        self._chaos_rng = random.Random(17)
        self._pincode_cache: dict[tuple[str, str], _PincodeCacheEntry] = {}
        self._http = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout_seconds,
            transport=transport,
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def _request(
        self,
        api_key: str,
        method: str,
        path: str,
        *,
        priority: str = "high",
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        on_retry: Callable[[int, str, float], Awaitable[None] | None] | None = None,
    ) -> dict[str, Any]:
        bucket = self.buckets.for_key(api_key)
        headers: dict[str, str] = {"Authorization": f"Bearer {api_key}"}
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key

        call_num = 0

        async def _once() -> httpx.Response:
            nonlocal call_num
            call_num += 1
            await bucket.acquire(priority=priority)
            if self.chaos_enabled and call_num == 1:
                roll = self._chaos_rng.random()
                if roll < 0.35:
                    return httpx.Response(500, text='{"error":"chaos_injected_500"}')
                if roll < 0.50:
                    return httpx.Response(
                        429,
                        text='{"error":"chaos_injected_429"}',
                        headers={"Retry-After": "1"},
                    )
            resp = await self._http.request(
                method,
                path,
                params=params,
                json=json_body,
                headers=headers,
            )
            if (
                self.chaos_enabled
                and method == "POST"
                and call_num == 1
                and resp.status_code < 400
                and self._chaos_rng.random() < 0.5
            ):
                raise httpx.RemoteProtocolError("chaos simulated dropped response after commit")
            return resp

        def _record_retry(attempt: int, reason: str, delay: float) -> Awaitable[None] | None:
            bucket.mark_retry()
            if on_retry is not None:
                return on_retry(attempt, reason, delay)
            return None

        resp = await run_with_retry(
            _once,
            policy=self.retry_policy,
            on_429=bucket.mark_429,
            on_5xx=bucket.mark_5xx,
            on_retry=_record_retry,
            monotonic_fn=self.monotonic_fn,
        )
        if not resp.content:
            return {}
        data = resp.json()
        return data if isinstance(data, dict) else {"data": data}

    async def list_ndr_page(
        self,
        api_key: str,
        *,
        status: str = "open",
        page: int = 1,
        per_page: int = 50,
    ) -> dict[str, Any]:
        return await self._request(
            api_key,
            "GET",
            "/v1/ndr",
            priority="low",
            params={"status": status, "page": page, "per_page": per_page},
        )

    async def get_ndr_by_awb(self, api_key: str, awb: str) -> dict[str, Any]:
        return await self._request(
            api_key,
            "GET",
            "/v1/ndr",
            priority="high",
            params={"awb": awb},
        )

    async def get_shipment(self, api_key: str, awb: str) -> dict[str, Any]:
        return await self._request(
            api_key,
            "GET",
            f"/v1/shipments/{awb}",
            priority="high",
        )

    async def check_pincode(self, api_key: str, pincode: str) -> dict[str, Any]:
        clean = pincode.strip()
        if not PINCODE_RE.match(clean):
            return {"pincode": clean, "serviceable": False, "reason": "invalid_format"}

        fp = key_fingerprint(api_key)
        cache_key = (fp, clean)
        now = self.monotonic_fn()
        cached = self._pincode_cache.get(cache_key)
        if cached is not None and now < cached.expires_at:
            return dict(cached.payload)

        payload = await self._request(
            api_key,
            "GET",
            f"/v1/pincodes/{clean}",
            priority="high",
        )
        serviceable = bool(payload.get("serviceable", payload.get("is_serviceable", False)))
        normalized = {**payload, "pincode": clean, "serviceable": serviceable}
        self._pincode_cache[cache_key] = _PincodeCacheEntry(
            serviceable=serviceable,
            payload=normalized,
            expires_at=now + self.pincode_cache_ttl_seconds,
        )
        return dict(normalized)

    async def schedule_reattempt(
        self,
        api_key: str,
        awb: str,
        *,
        target_date: date,
        slot: str,
        note: str = "",
        idempotency_key: str | None = None,
        on_retry: Callable[[int, str, float], Awaitable[None] | None] | None = None,
    ) -> dict[str, Any]:
        valid_date = validate_reattempt_date(target_date, clock=self.clock)
        valid_slot = validate_slot(slot)
        body = {"date": valid_date.isoformat(), "slot": valid_slot, "note": note}
        key = idempotency_key or build_idempotency_key(
            key_fingerprint(api_key), awb, "reattempt", body
        )
        return await self._request(
            api_key,
            "POST",
            f"/v1/shipments/{awb}/reattempt",
            priority="high",
            json_body=body,
            idempotency_key=key,
            on_retry=on_retry,
        )

    async def update_address(
        self,
        api_key: str,
        awb: str,
        *,
        line1: str,
        landmark: str,
        city: str,
        pincode: str,
        idempotency_key: str | None = None,
        on_retry: Callable[[int, str, float], Awaitable[None] | None] | None = None,
    ) -> dict[str, Any]:
        clean_pin = pincode.strip()
        # Hard precondition: no code path can write an unchecked or unserviceable pincode.
        pin_check = await self.check_pincode(api_key, clean_pin)
        if not pin_check.get("serviceable", False):
            raise PincodeNotServiceableError(
                clean_pin, f"Pincode {clean_pin} is not serviceable or invalid."
            )

        body = {
            "line1": line1.strip(),
            "landmark": landmark.strip(),
            "city": city.strip(),
            "pincode": clean_pin,
        }
        key = idempotency_key or build_idempotency_key(
            key_fingerprint(api_key), awb, "address", body
        )
        return await self._request(
            api_key,
            "POST",
            f"/v1/shipments/{awb}/address",
            priority="high",
            json_body=body,
            idempotency_key=key,
            on_retry=on_retry,
        )

    async def switch_prepaid(
        self,
        api_key: str,
        awb: str,
        *,
        idempotency_key: str | None = None,
        on_retry: Callable[[int, str, float], Awaitable[None] | None] | None = None,
    ) -> dict[str, Any]:
        body = {"mode": "prepaid"}
        key = idempotency_key or build_idempotency_key(
            key_fingerprint(api_key), awb, "payment_mode", body
        )
        return await self._request(
            api_key,
            "POST",
            f"/v1/shipments/{awb}/payment-mode",
            priority="high",
            json_body=body,
            idempotency_key=key,
            on_retry=on_retry,
        )

    async def mark_rto(
        self,
        api_key: str,
        awb: str,
        *,
        reason: str,
        idempotency_key: str | None = None,
        on_retry: Callable[[int, str, float], Awaitable[None] | None] | None = None,
    ) -> dict[str, Any]:
        body = {"reason": reason.strip()}
        key = idempotency_key or build_idempotency_key(
            key_fingerprint(api_key), awb, "rto", body
        )
        return await self._request(
            api_key,
            "POST",
            f"/v1/shipments/{awb}/rto",
            priority="high",
            json_body=body,
            idempotency_key=key,
            on_retry=on_retry,
        )

    async def opt_out(
        self,
        api_key: str,
        awb: str,
        *,
        idempotency_key: str | None = None,
        on_retry: Callable[[int, str, float], Awaitable[None] | None] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        key = idempotency_key or build_idempotency_key(
            key_fingerprint(api_key), awb, "opt_out", body
        )
        return await self._request(
            api_key,
            "POST",
            f"/v1/shipments/{awb}/opt-out",
            priority="high",
            json_body=body,
            idempotency_key=key,
            on_retry=on_retry,
        )

    async def register_webhook(self, api_key: str, url: str) -> dict[str, Any]:
        return await self._request(
            api_key,
            "POST",
            "/v1/webhooks",
            priority="high",
            json_body={"url": url},
        )
