# Walkthrough Prep & Submission Cheat Sheet

## 1. Portal Submission — "What you built, in 3 lines" (524 / 600 chars)

> Built Rescue Desk, a WhatsApp-style AI delivery recovery agent and Gurugram ops console for Dellivery COD NDRs. FastAPI polls the TMS, masks PII, extracts intents across English, Hinglish, Hindi and Tamil, validates IST dates (no Sundays) and live pincodes in deterministic code, and writes back once via a Postgres outbox with deterministic Idempotency-Keys, 24-rpm priority buckets, and dropped-response reconciliation. Next: Wire live Meta WhatsApp Business templates, Redis-backed multi-worker outbox locks, and native regional copy QA.

---

## 2. Three Mandatory Walkthrough Stories (Rehearse Out Loud)

### Story A — Wrong Reschedule Told to Ritu (Own Failure First, Explain Second)
1. **Own it immediately (no jargon):** *"Ritu, that reschedule should not have happened—we caught it, paused automated reschedules on that flow, and we are fixing the affected shipments right now."*
2. **Root-cause categories I check in `timeline_events` & `tms_outbox`:**
   - Date resolution bug (e.g., `"kal"` resolved against UTC instead of `Asia/Kolkata` around midnight IST).
   - Sunday or +4 day rule slipped past validation (`app/tms/dates.py`).
   - Duplicate booking from a retry without `Idempotency-Key` (`app/tms/outbox.py`).
   - Customer changed slot mid-chat while an earlier outbox write was in flight (`ShipmentLockRegistry`).
3. **Find blast radius in 30 seconds:** Query `tms_outbox` + `timeline_events` (`write_success` for `action='reattempt'`) grouped by `brand` and `date` in the Reliability / Shipment Detail screens to list every affected AWB.
4. **Prevention layers already built:** `app/clock.py` single IST clock, hard date/Sunday gate inside `TMSClient.schedule_reattempt`, per-shipment `asyncio.Lock`, deterministic `Idempotency-Key` + `tms_outbox`, and `SHADOW_MODE=true` for ops approval.
5. **Immediate remediation:** Flip `SHADOW_MODE=true` (or hit **Take over** on active chats), export affected AWBs, correct slots in TMS, message customers an apology with the corrected slot, and add a frozen-clock regression test in `tests/unit/test_dates.py`.

### Story B — Scoping Trade-Offs
- *"In 5 days, a wrong TMS write costs courier penalties and brand churn, while a missing UI polish or voice widget does not. So I spent Days 1–4 on rate-limited TMS retries, deterministic `Idempotency-Key` outbox reconciliation, IST date/pincode validators, `STOP`/guardrail safety, and a 300-conversation eval harness—and kept the background worker in-process (`asyncio` + Postgres) and Voice as a browser simulator instead of adding Celery/Redis or Twilio complexity before core reliability was proven."*

### Story C — Week-1 Production Metrics & Pause Thresholds
Cite [docs/week1-metrics.md](../week1-metrics.md) numbers cold:
- **Pause immediately (`SHADOW_MODE=true`):** Wrong-reschedule rate **> 1%** (or *any* Sunday booking), opt-out spike **> 6%**, or cost per rescued shipment **> ₹5** (target `< ₹10`, current simulated `₹0.57`).
- **Watch closely:** 30m first-contact SLA, TMS `429` (>3%) / `5xx` (>15%), outbox oldest pending age (>120s), guardrail blocks (>2%), human takeover rate (>25%), and Day-7 RTO delta vs control brands.

---

## 3. Hard Module Questions (Self-Quiz)

1. **`app/tms/outbox.py`:** *What happens if the app crashes after inserting `in_flight` and before updating `done`, and meanwhile the TMS actually committed?*
   - **Bad answer:** "We retry with a new UUID or fail the shipment."
   - **Good answer:** "Startup `sweep_pending_outbox` picks up `pending` and `in_flight` rows and retries with the exact same persisted `idempotency_key`. Even if the response drops across all retries, `execute_tms_write` calls `GET /v1/shipments/{awb}`, checks `timeline` for `REATTEMPT_SCHEDULED`/`ADDRESS_UPDATED`, and reconciles the outbox row to `done`."
2. **`app/tms/ratelimit.py`:** *Why reserve 6 tokens for high-priority calls?*
   - **Good answer:** "A full 2,000-NDR sync takes 40 pages (nearly 2 minutes of a 24-rpm budget). Without reserving 6 tokens (`poll_reserve=6`), background polling would starve live customer replies and pincode checks."
3. **`app/agent/machine.py`:** *Why doesn't the LLM execute TMS writes directly?*
   - **Good answer:** "LLMs extract JSON slots only. Deterministic code owns IST date math, Sunday rejection, `GET /v1/pincodes/{pincode}` verification, `STOP` silencing, and `tms_outbox` execution—so prompt injection cannot touch the TMS."
4. **`app/agent/guardrails.py`:** *How do you prevent false blocks on your own refusal templates?*
   - **Good answer:** "Every template in `templates.py` is unit-tested against `check_outgoing_reply`. Guardrail patterns match affirmative offer clauses (`10% off`, `give you a discount`, `छूट मिलेगी`, `தள்ளுபடி தருவோம்`) rather than banning the noun `'discount'` in explicit refusals."
5. **`app/metrics.py`:** *Why isn't `rto` or `opt_out` counted in `rescued_count`?*
   - **Good answer:** "RTO still incurs ₹150–₹200 return freight, and `opt_out`/`close_politely` did not save the delivery. Only confirmed `reattempt`, `address_update`, and `prepaid` shipments whose `tms_outbox` row reached `done` count as rescued."
