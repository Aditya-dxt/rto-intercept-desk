# Discovery Note — Dellivery NDR Rescue Pilot

**Author:** Forward Deployed Engineer (5-day placement)
**Sponsor:** Ritu Malhotra, Head of Last-Mile Operations, Dellivery
**Date:** 21 Dec 2026

## 1. Context and Today's Process

Dellivery ships for 2,000 D2C brands across India. About 18% of cash-on-delivery (COD) orders fail on the first delivery attempt, generating a Non-Delivery Report (NDR) across five main failure reasons: `CUSTOMER_NOT_REACHABLE` (37.9% of the 2,000 pilot events), `ADDRESS_ISSUE` (23.1%), `FUTURE_DELIVERY_REQUESTED` (13.5%), `CUSTOMER_REFUSED` (13.3%), and `COD_NOT_READY` (12.3%).

Today, a 40-person NDR desk in Gurugram works through failed shipments manually by calling customers from spreadsheets. Because phone outreach happens hours after the failed attempt, the desk reaches only ~35% of customers—often after the courier has already initiated Return-to-Origin (RTO). Each RTO costs the brand ₹150 to ₹200 in two-way freight, pushing pilot-brand RTO rates to 31% and driving brand churn.

## 2. Users and Stakeholders

| Persona | Needs & Pain Points | How Rescue Desk Helps |
|---|---|---|
| **Gurugram NDR Desk Agents (40 staff)** | Spend hours dialing unreachable numbers; handle angry calls and manual spreadsheet updates. | AI handles first contact, reminders, and structured collection; desk focuses on escalations and 1-click human takeover. |
| **Ritu Malhotra (Ops Head)** | Needs pilot RTO down without brand escalations or >₹10/shipment cost. | Live metrics (contacted %, rescued %, TTR, ₹/rescued), strict no-discount guardrails, shadow mode option. |
| **D2C Brands (2,000 total; 10 in pilot)** | Losing ₹150–₹200 per RTO; touchy about unauthorized discounts or spam. | Per-brand tone/action rules, fast chat recovery, zero unauthorized promises. |
| **End Customers** | Miss calls during work, prefer regional scripts, dislike repeated spam. | Short WhatsApp-style chat in English, Hinglish, Hindi (Devanagari), or Tamil; max 1 reminder; instant `STOP` opt-out. |

## 3. Pilot Success Metrics (4-Week Target)

| Metric | Baseline | 4-Week Pilot Target | Definition |
|---|---|---|---|
| **Time to first contact** | Hours (manual spreadsheet) | **< 30 minutes** | `first_contact_at - ndr_attempted_at` |
| **Pilot RTO rate** | 31% | **< 24%** | Shipments returning to origin / total COD shipments |
| **Re-attempt delivery success** | ~35% reached manually | **> 70%** | Rescheduled/corrected attempts delivered on next run |
| **Median time to resolve (TTR)** | > 4 hours | **< 2 hours** | `resolved_at - ndr_attempted_at` across resolved NDRs |
| **AI + messaging cost / rescue** | Manual desk labor | **< ₹10 / rescued** | Token cost + channel fee divided by TMS-confirmed rescues |

## 4. Scope vs. Explicitly Out of Scope (5-Day Pilot)

Driven directly by the kick-off call:
- **In scope (v1 pilot):**
  - **Polling-first NDR ingestion:** Karan noted *"There's a webhook too but honestly it drops events sometimes, so poll anyway."* We poll `GET /v1/ndr` (50/page) with resumable cursor and keep `POST /api/webhooks/tms` as a secondary fast path, both feeding the same idempotent ingest.
  - **Idempotent TMS write-back:** Karan warned that retrying without `Idempotency-Key` double-booked a courier last quarter. Every write uses a deterministic `Idempotency-Key`, a local Postgres `tms_outbox`, rate limiting under 30 req/min (`429` + `Retry-After`), and backoff on `5xx`.
  - **Multilingual chat & hard validation:** Fatima flagged Hinglish (North), Devanagari Hindi (UP/Bihar), and Tamil script (TN), plus wrong pincodes and angry customers. Code—not the LLM—validates re-attempt dates (today to +3 days IST, no Sundays, `morning`/`afternoon`/`evening`), checks `GET /v1/pincodes/{pincode}` before address writes, blocks discounts/refunds, sends 1 reminder then escalates, and enforces `STOP` opt-outs.
  - **Ops Console ("Rescue Desk"):** Live queue, chat transcript, append-only shipment timeline, human takeover, metrics, per-brand config, and reliability panel.
- **Explicitly out of scope (deferred to Week 2+):**
  - Live Meta WhatsApp Business API template approval and production webhook signing (pilot uses a WhatsApp-style web simulator).
  - Live telephony/SIP trunking for outbound voice calls (bonus voice fallback is a browser simulator unless Twilio is wired).
  - Payment gateway checkout hosting (TMS `POST /v1/shipments/{awb}/payment-mode` triggers the courier's own link).
  - Multi-worker distributed queues (single in-process scheduler suffices for 2,000 events).

## 5. Risks and Mitigations

| Category | Risk | Mitigation |
|---|---|---|
| **Operational** | Wrong reschedule (Sunday, past slot, or double-booked courier) triggers courier penalties. | Deterministic IST date/slot validator in code (`clock.py`); `Idempotency-Key` + `tms_outbox` + reconciliation via `GET /v1/shipments/{awb}`. |
| **Technical** | TMS `429` rate limit (30 req/min) or dropped write responses cause lost or duplicate updates. | Per-key token bucket capped at 24 rpm with write-lane priority over polling; retry with identical key after dropped responses. |
| **Legal / Privacy** | Raw phone numbers or addresses sent to LLM logs; messaging customers after `STOP` violates Indian telecom/data rules. | Single `mask()` utility before all LLM calls and logs; pre-LLM deterministic `STOP` detection in 4 scripts calling `/opt-out` and blocking all outbound paths. |
| **AI / Brand** | LLM hallucinates a 10% discount or refund to save an RTO (as happened last year). | System prompt rule + deterministic post-generation guardrail checking all 4 scripts; violations swap to reviewed fallback templates and log `guardrail_blocked`. |
