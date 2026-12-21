# Phase 1 Walkthrough — Foundation & TMS Client Core

## What was built
1. **Repository & secret hygiene:** `.gitignore` (excluding `.env`, `data/pack/`, `docs/source/`), `.env.example`, `pyproject.toml`, `Makefile`, `pre-commit` with `detect-secrets` + `gitleaks`, and GitHub Actions CI.
2. **Configuration & single IST clock (`app/config.py`, `app/clock.py`):** Settings from environment variables and one `Clock` class pinned to `Asia/Kolkata` with injection support for midnight-IST testing.
3. **TMS Client Layer (`app/tms/`):**
   - `ratelimit.py`: Per-API-key token bucket capped at 24 rpm (under the 30 rpm TMS ceiling), with a 6-token reserve for high-priority writes and pincode checks ahead of polling, plus `429` `Retry-After` pauses.
   - `retry.py`: Exponential backoff with full jitter on `5xx`, timeouts, and `RemoteProtocolError` (dropped responses), capped by attempts and elapsed time, never retrying non-`429` `4xx`.
   - `idempotency.py`: Deterministic `sha256(tenant_fingerprint | awb | action | canonical_json(params))` keys.
   - `dates.py`: Rejects dates outside today..+3 days IST and Sundays before any network call.
   - `client.py`: Async `httpx` gateway enforcing rate limits, retries, date validation, and mandatory `check_pincode` before `update_address`.
4. **Fake TMS & tests (`tests/fake_tms.py`):** Simulates `429`, `500` storms, dropped write responses, unserviceable pincodes, and double-booking when `Idempotency-Key` is missing.

## Why this way
The rest of the application imports `TMSClient` and never calls `httpx` directly against the TMS. Putting rate limiting, retries, date rules, and pincode preconditions inside `app/tms/` guarantees that neither the agent, eval hooks, nor future ops endpoints can bypass safety checks.

## Sharpest edge case
**Midnight IST Sunday crossing + dropped write responses:** A server running in UTC at `18:45 UTC` on Saturday is already `00:15 IST` on Sunday. Using `app/clock.py` ensures date windows and Sunday rejection always use `Asia/Kolkata`. On dropped write responses (`RemoteProtocolError` after the TMS already committed the write), `run_with_retry` retries with the exact same `Idempotency-Key`, so `FakeTMSState` returns the cached response instead of creating a second booking.

## How I would explain it out loud
"Every TMS call goes through `app/tms/client.py`. Each tenant API key gets its own 24-rpm token bucket where customer writes jump ahead of background polling. Writes attach a deterministic `Idempotency-Key` hashed from tenant, AWB, action, and canonical parameters—if the TMS drops the response after committing, retrying with that same key dedupes cleanly instead of double-booking a courier. Date bounds in IST and live pincode checks run inside the TMS client itself so no upstream bug can schedule a Sunday or an unserviceable pincode."
