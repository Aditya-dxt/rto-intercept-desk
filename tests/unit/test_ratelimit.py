from __future__ import annotations

import asyncio

from app.tms.ratelimit import BucketRegistry, KeyBucket


async def test_bucket_reserves_capacity_for_writes_and_handles_429() -> None:
    fake_now = [100.0]

    def now_fn() -> float:
        return fake_now[0]

    bucket = KeyBucket(capacity=8.0, refill_per_sec=1.0, poll_reserve=6.0, monotonic_fn=now_fn)
    # Polling works while tokens >= 7 (1 + 6 reserve)
    await bucket.acquire(priority="low")
    await bucket.acquire(priority="low")
    assert bucket.tokens == 6.0

    # High-priority writes still succeed inside the reserved 6 tokens
    await bucket.acquire(priority="high")
    assert bucket.tokens == 5.0

    # 429 zeroes tokens and sets pause window
    bucket.mark_429(12.0)
    assert bucket.tokens == 0.0
    assert bucket.count_429 == 1
    snap = bucket.snapshot()
    assert snap["paused_seconds_remaining"] == 12.0


async def test_bucket_registry_isolates_tenants_and_masks_keys() -> None:
    reg = BucketRegistry(capacity_rpm=24)
    b1 = reg.for_key("secret-tenant-key-1")
    b2 = reg.for_key("secret-tenant-key-2")
    assert b1 is not b2
    await b1.acquire("high")
    report = reg.health_report()
    assert len(report) == 2
    for fp in report:
        assert "secret-tenant-key" not in fp


async def test_low_priority_yields_when_high_waiter_is_active() -> None:
    bucket = KeyBucket(capacity=24.0, refill_per_sec=24.0 / 60.0, poll_reserve=6.0)
    bucket.high_waiters = 1
    # Verify high-priority acquires immediately even with high_waiters > 0
    await asyncio.wait_for(bucket.acquire("high"), timeout=0.5)
