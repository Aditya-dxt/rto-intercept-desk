from __future__ import annotations

import random

import httpx
import pytest

from app.tms.retry import (
    NonRetryableTMSError,
    RetryExhaustedError,
    RetryPolicy,
    full_jitter_delay,
    run_with_retry,
)


def test_full_jitter_delay_stays_within_bounds() -> None:
    rng = random.Random(42)
    for attempt in range(1, 6):
        cap = min(8.0, 0.5 * (2 ** (attempt - 1)))
        d = full_jitter_delay(attempt, 0.5, 8.0, rng)
        assert 0.0 <= d <= cap


async def test_retry_recovers_from_5xx_and_dropped_response() -> None:
    calls = 0
    retries: list[tuple[int, str]] = []

    async def fake_sleep(_: float) -> None:
        return None

    async def flaky() -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, text="unavailable")
        if calls == 2:
            raise httpx.RemoteProtocolError("server disconnected without response")
        return httpx.Response(200, json={"ok": True})

    async def on_retry(attempt: int, reason: str, _delay: float) -> None:
        retries.append((attempt, reason))

    resp = await run_with_retry(
        flaky,
        policy=RetryPolicy(max_attempts=4, base_delay_seconds=0.1, max_delay_seconds=0.2),
        on_retry=on_retry,
        sleep_fn=fake_sleep,
        rng=random.Random(1),
    )
    assert resp.status_code == 200
    assert calls == 3
    assert retries == [(1, "HTTP_503"), (2, "RemoteProtocolError")]


async def test_retry_does_not_retry_400_client_errors() -> None:
    calls = 0

    async def bad_request() -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, text="bad date")

    with pytest.raises(NonRetryableTMSError) as exc:
        await run_with_retry(bad_request, policy=RetryPolicy(max_attempts=4))
    assert exc.value.status_code == 400
    assert calls == 1


async def test_retry_exhaustion_raises() -> None:
    async def fake_sleep(_: float) -> None:
        return None

    async def always_500() -> httpx.Response:
        return httpx.Response(500, text="boom")

    with pytest.raises(RetryExhaustedError):
        await run_with_retry(
            always_500,
            policy=RetryPolicy(max_attempts=3, base_delay_seconds=0.01),
            sleep_fn=fake_sleep,
        )
