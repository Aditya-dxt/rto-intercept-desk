# Changelog

All notable milestones for **Rescue Desk (`rto-intercept-desk`)**.

## [1.0.0-rc] — 2026-12-24
### Added
- `ARCHITECTURE.md` with system diagrams, 7-table schema, write-path sequence, trade-offs, and 2,000-brand scaling path.
- `docs/week1-metrics.md` production rollout telemetry and pause thresholds.
- `scripts/eval_harness.py` scoring **300/300 (100.0%)** on `sample_conversations.jsonl` (`11/11` `must_reject_pincode`, `₹0.57` estimated cost per rescued shipment).
- `scripts/live_smoke_test.py` for end-to-end verification against any deployed URL with a fresh TMS sandbox key.
- In-app Chaos fault toggle, `scripts/chaos_proxy.py`, browser Voice Simulator (`B3`), and multi-stage `Dockerfile` + Railway/Fly configs.

## [0.5.0] — 2026-12-24
### Added
- Post-generation promise and PII leak guardrails (`app/agent/guardrails.py`), two-strike safe reply composer (`app/agent/replies.py`), and root log `PIIMaskingFilter`.
- 45-dialogue multilingual matrix test suite and prompt-injection/opt-out silence verification (`99` tests passing).
- React + Vite + Tailwind Rescue Desk Ops Console (`console/`), `app/metrics.py`, SSE stream, takeover/handback, WhatsApp simulator, and brand policy editor (`101` tests passing).

## [0.1.0] — 2026-12-22
### Added
- Per-key 24-rpm rate limiter with write priority, full-jitter retries, deterministic `Idempotency-Key` builder, IST date/no-Sunday validator, and `TMSClient`.
- PostgreSQL 7-table schema, Alembic `0001_initial`, append-only masked timeline, resumable paginated poller, webhook receiver, and durable `tms_outbox` with dropped-response reconciliation.
