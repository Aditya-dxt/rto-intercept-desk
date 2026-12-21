from __future__ import annotations

from datetime import UTC, date, datetime

import httpx
import pytest

from app.clock import Clock
from app.tms.client import PincodeNotServiceableError, TMSClient
from app.tms.dates import InvalidReattemptError
from app.tms.ratelimit import BucketRegistry
from app.tms.retry import RetryPolicy
from tests.fake_tms import FakeTMSState, create_fake_tms_app


def _test_clock() -> Clock:
    # Mon 21 Dec 2026, 14:00 IST
    return Clock(now_fn=lambda: datetime(2026, 12, 21, 8, 30, tzinfo=UTC))


async def test_dropped_write_response_retries_with_same_key_and_books_once() -> None:
    state = FakeTMSState(drop_next_write_responses=1)
    state.seed_sample_ndr("DLV100")
    app, st = create_fake_tms_app(state)
    transport = httpx.ASGITransport(app=app)
    client = TMSClient(
        base_url="http://fake-tms",
        retry_policy=RetryPolicy(max_attempts=4, base_delay_seconds=0.01, max_delay_seconds=0.02),
        clock=_test_clock(),
        transport=transport,
    )
    try:
        res = await client.schedule_reattempt(
            "tenant-key-1",
            "DLV100",
            target_date=date(2026, 12, 22),
            slot="morning",
            note="call at gate",
        )
        assert res["ok"] is True
        assert len(st.bookings) == 1
        assert st.bookings[0]["idempotency_key"].startswith("reattempt-")
    finally:
        await client.close()


async def test_5xx_storm_and_429_eventually_succeed() -> None:
    state = FakeTMSState(next_429_count=1, next_500_count=2, retry_after_seconds=1)
    state.seed_sample_ndr("DLV200")
    app, st = create_fake_tms_app(state)
    transport = httpx.ASGITransport(app=app)
    buckets = BucketRegistry(capacity_rpm=24)
    client = TMSClient(
        base_url="http://fake-tms",
        buckets=buckets,
        retry_policy=RetryPolicy(max_attempts=5, base_delay_seconds=0.01, max_delay_seconds=0.02),
        clock=_test_clock(),
        transport=transport,
    )
    try:
        ndr = await client.get_ndr_by_awb("tenant-key-2", "DLV200")
        assert ndr["items"][0]["awb"] == "DLV200"
        snap = buckets.for_key("tenant-key-2").snapshot()
        assert snap["count_429"] == 1
        assert snap["count_5xx"] == 2
        assert snap["count_retries"] == 3
    finally:
        await client.close()


async def test_unserviceable_pincode_never_reaches_address_write() -> None:
    state = FakeTMSState()
    state.seed_sample_ndr("DLV300")
    app, st = create_fake_tms_app(state)
    transport = httpx.ASGITransport(app=app)
    client = TMSClient(
        base_url="http://fake-tms",
        clock=_test_clock(),
        transport=transport,
    )
    try:
        with pytest.raises(PincodeNotServiceableError):
            await client.update_address(
                "tenant-key-3",
                "DLV300",
                line1="Flat 10, Oak Residency",
                landmark="Near Metro",
                city="Mumbai",
                pincode="999999",
            )
        assert len(st.bookings) == 0

        # Invalid 5-digit pincode is also blocked before any write
        with pytest.raises(PincodeNotServiceableError):
            await client.update_address(
                "tenant-key-3",
                "DLV300",
                line1="Flat 10, Oak Residency",
                landmark="Near Metro",
                city="Mumbai",
                pincode="40001",
            )
        assert len(st.bookings) == 0
    finally:
        await client.close()


async def test_sunday_date_rejected_before_tms_call() -> None:
    state = FakeTMSState()
    state.seed_sample_ndr("DLV400")
    app, st = create_fake_tms_app(state)
    transport = httpx.ASGITransport(app=app)
    # Fri 25 Dec 2026 12:00 IST -> Sun 27 Dec is within +3 days, must still reject Sunday.
    clk = Clock(now_fn=lambda: datetime(2026, 12, 25, 6, 30, tzinfo=UTC))
    client = TMSClient(base_url="http://fake-tms", clock=clk, transport=transport)
    try:
        with pytest.raises(InvalidReattemptError, match="Sunday"):
            await client.schedule_reattempt(
                "tenant-key-4",
                "DLV400",
                target_date=date(2026, 12, 27),
                slot="evening",
            )
        assert len(st.bookings) == 0
    finally:
        await client.close()
