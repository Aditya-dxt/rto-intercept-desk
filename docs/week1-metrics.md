# Production Week-1 Monitoring & Rollout Playbook

What to instrument in Week 1 of a real Dellivery pilot rollout, normal expected ranges, and the exact thresholds that trigger an immediate pause or human-takeover escalation.

## 1. Instrumentation & Alert Thresholds

| Metric | Source | Target / Normal Band | Pause / Escalate Threshold | Action on Breach |
|---|---|---|---|---|
| **First-contact latency** | `first_contact_at - ndr_attempted_at` | Median < 10m; P95 < 30m | P95 > 25m for 30m | Pause poller page cap adjustment; verify worker health and TMS latency. |
| **TMS `429` rate** | `BucketRegistry.count_429` | < 1% of requests | > 3% in 15m window | Lower `TMS_RPM_LIMIT` from 24 to 18; throttle polling frequency. |
| **TMS `5xx` rate** | `BucketRegistry.count_5xx` | < 2% (sandbox ~5%) | > 15% over 10m | Enable `SHADOW_MODE=true` if TMS unstable; alert Karan (TMS team). |
| **Outbox oldest pending age** | `tms_outbox` (`pending`/`in_flight`) | < 15s | > 120s | Inspect worker loop & TMS connectivity; trigger manual sweep. |
| **Idempotency replay rate** | `WRITE_RETRY` / `reconciled=true` | < 3% | > 10% | Signals upstream TMS response drops; inspect booking ledger before resuming. |
| **Wrong-reschedule / correction rate** | Human ops edits after `reattempt` | < 0.5% | **> 1.0% or any Sunday/past booking** | **Immediate pause** (`SHADOW_MODE=true`), list affected AWBs via `tms_outbox`, remediate. |
| **Guardrail block rate** | `timeline_events` (`guardrail_blocked`) | < 0.5% | > 2% | Inspect blocked LLM prompts, tighten prompt instruction, or disable LLM composer. |
| **Customer `STOP` opt-out rate** | `opted_out` / contacted | < 3% | **> 6% in 2 hours** | Pause outbound openers for affected brand/language; review message tone with Fatima. |
| **Human takeover rate** | `taken_over_by` / active chats | 5–15% | > 25% | Review top escalation reasons (`clarify`, anger, unsupported edge cases). |
| **No-reply escalation rate** | `escalated` / contacted | 15–25% | > 40% | Verify WhatsApp delivery window and opener timing vs courier attempt. |
| **Clarification rate** | `llm_parse` (`intent=unknown`) | < 8% | > 15% | Sample unclear messages; expand NLU phrases/templates for missing dialect. |
| **Cost per rescued shipment** | `metrics.py` (`total_cost / rescued`) | ₹0.50 – ₹2.00 | **> ₹5.00** (ceiling ₹10) | Check token loops, prompt sizes, or excessive reminder retries. |
| **RTO delta vs. control brands** | Weekly cohort comparison | Pilot < Control by ≥ 4 pts | Pilot ≥ Control at Day 7 | Audit re-attempt delivery completion with courier partner before Week 2 expansion. |

## 2. Week-1 Shadow-to-Live Rollout Sequence

1. **Days 1–2 (Shadow Mode on 2 brands):** Run `SHADOW_MODE=true`. Agent chats and validates dates/pincodes, but `tms_outbox` queues writes as `proposed` for Gurugram ops desk 1-click approval (`POST /api/ops/outbox/{id}/approve`). Target: **0 wrong-reschedule approvals**.
2. **Days 3–4 (Auto-write on `CUSTOMER_NOT_REACHABLE` & `COD_NOT_READY`):** Enable `SHADOW_MODE=false` for low-risk slot/prepaid flows while keeping ops spot-checking `ADDRESS_ISSUE`.
3. **Days 5–7 (Full 5-reason pilot):** Enable all 5 NDR reason codes across the 10 pilot brands with automated alerts on the thresholds above.
