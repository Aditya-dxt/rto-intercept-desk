# Phase 2 Walkthrough — Persistence, Ingest, Outbox & Timeline

## What was built
1. **Postgres Schema & Alembic (`app/db/models.py`, `alembic/`):** Seven tables (`shipments`, `conversations`, `messages`, `timeline_events`, `tms_outbox`, `brand_config`, `poll_state`) keyed by `(tenant_key_hash, awb)` so multiple sandbox keys never collide. Raw phones and tenant API keys are encrypted at rest via `app/security.py` (`FieldCipher`) while `phone_masked` is stored for display.
2. **Append-only Timeline (`app/timeline.py`):** One central writer (`record_timeline_event`) that runs `mask()` on every JSON payload before persisting.
3. **Shared Ingest, Poller & Webhook (`app/tms/ingest.py`, `app/tms/poller.py`, `app/api/webhooks.py`):** Both paginated polling (`GET /v1/ndr` reading the live `"data"` list wrapper) and `POST /api/webhooks/tms` route into `ingest_ndr_event()`, deduping on `(tenant_key_hash, awb)` and `(tenant_key_hash, ndr_id)`.
4. **Durable Outbox (`app/tms/outbox.py`):** Per-shipment `asyncio.Lock` serializes turns; `tms_outbox` rows are inserted (`pending`) and moved to `in_flight` *before* calling the TMS; `RetryExhaustedError` triggers `GET /v1/shipments/{awb}` timeline reconciliation; `sweep_pending_outbox()` re-drives interrupted rows on startup.
5. **Seed & Local Infra (`docker-compose.yml`, `scripts/seed.py`):** Postgres 16 compose service and CLI seed script marking demo rows `is_seeded=True`.

## Why this way
Probing the live TMS sandbox before coding revealed that `GET /v1/ndr` returns `{"data": [...], "next_page": ...}` (not `"items"`), and `GET /v1/shipments/{awb}` records uppercase timeline event names (`REATTEMPT_SCHEDULED`, `ADDRESS_UPDATED`, etc.). Writing the outbox row before the HTTP call lets us recover cleanly whether the crash happens locally or the TMS drops the response after committing.

## Sharpest edge case
**Ambiguous write after dropped responses:** If the TMS executes a `reattempt` write and drops the HTTP response across every retry, `execute_tms_write` does not mark the shipment failed blindly—it reads `GET /v1/shipments/{awb}`, verifies `REATTEMPT_SCHEDULED` in the TMS timeline, and marks the outbox row `done` with `reconciled=True`.

## How I would explain it out loud
"Before calling any TMS write endpoint, we acquire a per-shipment lock and insert a `tms_outbox` row with a deterministic `Idempotency-Key`. If the row is already `done`, we return the stored response without touching the TMS. If the server crashes mid-request or the TMS drops the response, either the startup sweep re-drives the exact same key or our reconciliation step reads `GET /v1/shipments/{awb}` to confirm whether the write landed."
