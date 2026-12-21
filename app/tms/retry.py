from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx


class NonRetryableTMSError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class RetryExhaustedError(Exception):
    def __init__(self, message: str, last_error: Exception | None = None) -> None:
        super().__init__(message)
        self.last_error = last_error


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 4
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 8.0
    max_elapsed_seconds: float = 25.0


def full_jitter_delay(attempt: int, base: float, cap: float, rng: random.Random) -> float:
    ceiling = min(cap, base * (2 ** max(0, attempt - 1)))
    return rng.uniform(0.0, ceiling)


def parse_retry_after(header_val: str | None) -> float | None:
    if not header_val:
        return None
    try:
        return max(0.5, float(header_val.strip()))
    except ValueError:
        return None


def is_retryable_exception(exc: Exception) -> bool:
    return isinstance(
        exc,
        (
            httpx.TimeoutException,
            httpx.ConnectError,
            httpx.RemoteProtocolError,
            httpx.ReadError,
        ),
    )


async def run_with_retry(
    fn: Callable[[], Awaitable[httpx.Response]],
    policy: RetryPolicy,
    on_429: Callable[[float | None], None] | None = None,
    on_5xx: Callable[[], None] | None = None,
    on_retry: Callable[[int, str, float], Awaitable[None] | None] | None = None,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    monotonic_fn: Callable[[], float] = time.monotonic,
    rng: random.Random | None = None,
) -> httpx.Response:
    """Retry 429, 5xx, and transport/dropped-response failures with full jitter."""
    rand = rng or random.Random()
    started = monotonic_fn()
    last_exc: Exception | None = None

    for attempt in range(1, policy.max_attempts + 1):
        try:
            resp = await fn()
        except Exception as exc:
            if not is_retryable_exception(exc):
                raise
            last_exc = exc
            reason = type(exc).__name__
        else:
            if resp.status_code < 400:
                return resp
            if resp.status_code == 429:
                retry_after = parse_retry_after(resp.headers.get("Retry-After"))
                if on_429:
                    on_429(retry_after)
                reason = "HTTP_429"
                last_exc = NonRetryableTMSError(429, f"Rate limited: {resp.text}")
                delay = retry_after if retry_after is not None else full_jitter_delay(
                    attempt, policy.base_delay_seconds, policy.max_delay_seconds, rand
                )
            elif 500 <= resp.status_code < 600:
                if on_5xx:
                    on_5xx()
                reason = f"HTTP_{resp.status_code}"
                last_exc = NonRetryableTMSError(resp.status_code, f"TMS 5xx: {resp.text}")
                delay = full_jitter_delay(
                    attempt, policy.base_delay_seconds, policy.max_delay_seconds, rand
                )
            else:
                raise NonRetryableTMSError(
                    resp.status_code, f"TMS {resp.status_code}: {resp.text[:300]}"
                )

            if attempt >= policy.max_attempts:
                break
            elapsed = monotonic_fn() - started
            if elapsed + delay > policy.max_elapsed_seconds:
                break
            if on_retry:
                maybe_awaitable = on_retry(attempt, reason, delay)
                if maybe_awaitable is not None:
                    await maybe_awaitable
            await sleep_fn(delay)
            continue

        # Transport / timeout / dropped-response branch
        if attempt >= policy.max_attempts:
            break
        delay = full_jitter_delay(
            attempt, policy.base_delay_seconds, policy.max_delay_seconds, rand
        )
        elapsed = monotonic_fn() - started
        if elapsed + delay > policy.max_elapsed_seconds:
            break
        if on_retry:
            maybe_awaitable = on_retry(attempt, reason, delay)
            if maybe_awaitable is not None:
                await maybe_awaitable
        await sleep_fn(delay)

    raise RetryExhaustedError(
        f"TMS request failed after {policy.max_attempts} attempts", last_error=last_exc
    )
