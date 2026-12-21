from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field


def key_fingerprint(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:12]


@dataclass
class KeyBucket:
    """In-process token bucket for one TMS API key with write priority and 429 pause."""

    capacity: float = 24.0
    refill_per_sec: float = 24.0 / 60.0
    poll_reserve: float = 6.0
    monotonic_fn: Callable[[], float] = time.monotonic

    tokens: float = field(init=False)
    last_refill: float = field(init=False)
    paused_until: float = 0.0
    high_waiters: int = 0
    total_requests: int = 0
    count_429: int = 0
    count_5xx: int = 0
    count_retries: int = 0
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def __post_init__(self) -> None:
        self.tokens = self.capacity
        self.last_refill = self.monotonic_fn()

    def _refill(self, now: float) -> None:
        elapsed = max(0.0, now - self.last_refill)
        if elapsed > 0:
            self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_sec)
            self.last_refill = now

    async def acquire(self, priority: str = "high") -> None:
        if priority not in ("high", "low"):
            raise ValueError(f"Invalid priority lane: {priority}")

        if priority == "high":
            self.high_waiters += 1
        try:
            while True:
                wait_for = 0.0
                async with self._lock:
                    now = self.monotonic_fn()
                    self._refill(now)

                    if now < self.paused_until:
                        wait_for = self.paused_until - now
                    elif priority == "low" and self.high_waiters > 0:
                        wait_for = 0.2
                    else:
                        min_tokens = 1.0 if priority == "high" else (1.0 + self.poll_reserve)
                        if self.tokens >= min_tokens:
                            self.tokens -= 1.0
                            self.total_requests += 1
                            return
                        needed = min_tokens - self.tokens
                        wait_for = max(0.05, needed / self.refill_per_sec)

                await asyncio.sleep(wait_for)
        finally:
            if priority == "high":
                self.high_waiters = max(0, self.high_waiters - 1)

    def mark_429(self, retry_after_seconds: float | None) -> None:
        now = self.monotonic_fn()
        delay = max(1.0, retry_after_seconds if retry_after_seconds is not None else 5.0)
        self.paused_until = max(self.paused_until, now + delay)
        self.tokens = 0.0
        self.count_429 += 1

    def mark_5xx(self) -> None:
        self.count_5xx += 1

    def mark_retry(self) -> None:
        self.count_retries += 1

    def snapshot(self) -> dict[str, object]:
        now = self.monotonic_fn()
        self._refill(now)
        return {
            "capacity_rpm": int(self.capacity),
            "tokens_available": round(self.tokens, 2),
            "paused_seconds_remaining": round(max(0.0, self.paused_until - now), 2),
            "total_requests": self.total_requests,
            "count_429": self.count_429,
            "count_5xx": self.count_5xx,
            "count_retries": self.count_retries,
        }


class BucketRegistry:
    """Maintains an isolated rate-limit bucket per TMS API key."""

    def __init__(
        self,
        capacity_rpm: int = 24,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.capacity_rpm = capacity_rpm
        self.monotonic_fn = monotonic_fn
        self._buckets: dict[str, KeyBucket] = {}

    def for_key(self, api_key: str) -> KeyBucket:
        fp = key_fingerprint(api_key)
        bucket = self._buckets.get(fp)
        if bucket is None:
            bucket = KeyBucket(
                capacity=float(self.capacity_rpm),
                refill_per_sec=float(self.capacity_rpm) / 60.0,
                monotonic_fn=self.monotonic_fn,
            )
            self._buckets[fp] = bucket
        return bucket

    def health_report(self) -> dict[str, dict[str, object]]:
        return {fp: bucket.snapshot() for fp, bucket in self._buckets.items()}
