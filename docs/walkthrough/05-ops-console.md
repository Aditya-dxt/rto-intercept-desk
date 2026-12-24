# Phase 5 Walkthrough — Rescue Desk Ops Console & Metrics

## What was built
1. **Metrics Engine (`app/metrics.py`):** Computes contacted rate, 30-minute first-contact SLA rate, rescued % (counting only `reattempt`, `address_update`, and `prepaid` shipments whose `tms_outbox` write succeeded), median/mean time to resolve, outcome and language breakdowns, ₹ cost per rescued shipment, and ₹ saved against a configurable ₹175 RTO midpoint.
2. **Ops, Chat & Brand APIs (`app/api/ops.py`, `app/api/ops_events.py`, `app/api/chat.py`, `app/api/brands.py`):**
   - Filterable queue (`status`, `reason_code`, `brand`, `language`, `flagged`, `q`), full shipment detail (chat, append-only masked timeline, outbox rows), 1-click human takeover/handback, manual ops reply, outbox replay and shadow-mode approval, TMS health snapshot, SSE live stream (`/api/ops/stream`), WhatsApp simulator routes, and live brand policy updates.
3. **Dispatch Console (`console/`):** React + Vite + TypeScript + Tailwind SPA built into `console/dist` and served by FastAPI (`app/main.py`) on a single URL. Uses a warm paper-white (`#F6F3EC`) ledger layout, `Fraunces` + `Instrument Sans` + `JetBrains Mono` + `Noto Sans Devanagari` + `Noto Sans Tamil`, `j`/`k`/`t` shortcuts, URL-synced filters, WhatsApp phone simulator with 9 quick-fill scenario chips, and a no-reply fast-forward trigger.

## Why this way
Serving the built Vite bundle from FastAPI means evaluators open one live URL in incognito with zero CORS or cross-origin SSE issues. Putting exact metric definitions in `app/metrics.py` and returning them to UI tooltips guarantees the UI numbers and walkthrough explanations never drift.

## Sharpest edge case
**Takeover pausing every outbound path + outbox replay key reuse:** Clicking "Take over" sets `taken_over_by` on the shipment in Postgres; both `process_customer_message` and `trigger_no_reply_tick` check that flag before running any agent turn or reminder. Meanwhile, `replay_outbox_row` falls back cleanly to configured keys if a seeded row was encrypted under a different key, and reuses the stored `Idempotency-Key`.

## How I would explain it out loud
"The Ops Console is a single-URL React ledger backed by FastAPI and SSE. Operators filter the live queue with URL-synced links and `j`/`k`/`t` shortcuts, click into any AWB to see masked chat transcripts alongside the append-only timeline, take over immediately to pause the AI, replay any TMS outbox write with its exact `Idempotency-Key`, and inspect live rate-limit and 429/5xx telemetry in the Reliability tab."
