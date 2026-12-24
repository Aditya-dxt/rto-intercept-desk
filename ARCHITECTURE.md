# Architecture — Rescue Desk (`rto-intercept-desk`)

## 1. System Overview

Rescue Desk is a single-deployable web service (FastAPI + built React SPA) backed by PostgreSQL. The system polls Dellivery's TMS NDR feed, accepts optional webhooks, orchestrates multilingual recovery chats, validates every mutation in deterministic Python, and writes confirmed outcomes back through a transactional outbox.

```mermaid
flowchart LR
    TMS["Dellivery TMS API\n30 rpm · random 5xx · dropped writes"]
    POLL["In-Process Poller\napp/tms/poller.py (50/page)"]
    HOOK["Webhook Receiver\nPOST /api/webhooks/tms"]
    ING["Shared Ingest\napp/tms/ingest.py"]
    PG[("PostgreSQL 16\n7 tables · Alembic")]
    AGENT["Agent Pipeline\nmask() -> NLU -> state machine -> guardrails"]
    OUTBOX["Durable Outbox\napp/tms/outbox.py (per-AWB lock)"]
    CLIENT["TMS Client\n24 rpm bucket · write priority · full jitter"]
    UI["Ops Console SPA\nconsole/dist served at / + SSE /api/ops/stream"]

    TMS -->|"GET /v1/ndr"| POLL --> ING
    TMS -->|"POST ndr.created"| HOOK --> ING
    ING --> PG
    UI <-->|"HTTP + SSE"| AGENT
    AGENT <--> PG
    AGENT --> OUTBOX --> CLIENT
    CLIENT -->|"GET /pincodes · POST + Idempotency-Key"| TMS
```

---

## 2. Data Model (PostgreSQL)

All 7 tables are managed via Alembic (`alembic/versions/0001_initial.py`):

| Table | Key / Indexes | Responsibility |
|---|---|---|
| `shipments` | PK `(tenant_key_hash, awb)`, unique `(tenant_key_hash, ndr_id)` | Holds NDR metadata, encrypted raw phone (`phone_enc`) and tenant key (`tenant_key_enc`), masked phone, status, outcome, `opted_out`, `escalated`, `taken_over_by`, `first_contact_at`, `resolved_at`. |
| `conversations` | PK `id` (UUID), FK `(tenant_key_hash, awb)` | Stores detected language, state (`opened`, `collecting`, `confirming`, `done`, `rto`, `closed_abuse`, `opted_out`, `escalated`, `reminder_sent`), and JSONB `state_data`. |
| `messages` | PK `id`, FK `conversation_id` | Stores `in`/`out`/`ops` messages, language tag, and `llm_usage` (`tokens_in`, `tokens_out`, `model`, `cost_inr`). |
| `timeline_events` | PK `id`, index `(tenant_key_hash, awb, ts)` | Append-only audit log of every event (`ndr_ingested`, `opener_sent`, `pincode_checked`, `llm_parse`, `validation_failed`, `guardrail_blocked`, `write_attempt`, `write_retry`, `write_success`, `voice_call`, etc.) with `mask()`-ed JSONB payloads. |
| `tms_outbox` | PK `id`, unique `idempotency_key` | Pre-HTTP persistent write log (`pending`, `in_flight`, `done`, `failed`, `proposed`), attempt count, HTTP status, and cached response body. |
| `brand_config` | PK `brand` | Runtime per-brand policy (`tone`, `allow_prepaid`, `allow_address_update`, `languages`, `sender_name`). |
| `poll_state` | PK `tenant_key_hash` | Resumable cursor (`last_page`, `last_full_sync_at`, ingestion counters). |

---

## 3. Write Path & Dropped-Response Recovery

A TMS write can commit on Dellivery's server and drop the HTTP response before reaching our client. The outbox guarantees at-most-once booking per logical action:

```mermaid
sequenceDiagram
    participant Runner as app/agent/runner.py
    participant Lock as ShipmentLockRegistry
    participant DB as PostgreSQL (tms_outbox)
    participant Client as app/tms/client.py
    participant TMS as Dellivery TMS

    Runner->>Lock: acquire((tenant_key_hash, awb))
    Runner->>DB: SELECT by idempotency_key = sha256(tenant|awb|action|canonical_json)
    alt Outbox row already "done"
        DB-->>Runner: Return stored response_body (no HTTP call)
    else New write
        Runner->>DB: INSERT row (status="pending" -> "in_flight", attempts+=1)
        Runner->>Client: POST /v1/shipments/{awb}/... [Idempotency-Key]
        alt 200 OK
            TMS-->>Client: JSON response
            Runner->>DB: UPDATE status="done", append WRITE_SUCCESS
        else RemoteProtocolError / 5xx / timeout
            Client->>TMS: Retry with SAME Idempotency-Key (full-jitter backoff)
            opt RetryExhaustedError
                Runner->>Client: GET /v1/shipments/{awb}
                TMS-->>Runner: timeline includes REATTEMPT_SCHEDULED / ADDRESS_UPDATED
                Runner->>DB: Reconcile -> UPDATE status="done" (reconciled=true)
            end
        end
    end
    Runner->>Lock: release
```

---

## 4. Agent Turn Pipeline

1. **Inbound persistence & gates:** Persist customer message; immediately return `[]` if `shipment.opted_out` or `shipment.taken_over_by` is set.
2. **Pre-LLM safety checks (`app/agent/nlu.py`):** Detect `STOP`/opt-out in 4 languages/scripts, abuse lexicon, discount/refund demands, and normalized Devanagari/Tamil pincode digits without depending on an LLM.
3. **Masking (`app/security.py`):** `mask()` strips phone numbers, street lines, and bearer tokens before any LLM call, log record (`PIIMaskingFilter`), or timeline event.
4. **Hybrid NLU + Code Validators:** Code resolves IST dates (`app/clock.py`, today..+3d, no Sundays, no already-started slots today) and checks live pincodes (`GET /v1/pincodes/{pincode}`). Gemini (`4s` timeout) is called only for ambiguous turns and returns JSON only.
5. **State machine (`app/agent/machine.py`):** Pure `evaluate_turn` applies priority `opt_out > abuse > concrete request (+ no_promise) > redirect` and returns `TMSWriteSpec` items.
6. **Two-strike output guardrail (`app/agent/guardrails.py`):** Any LLM-composed reply is scanned across all 4 languages for forbidden promises, raw phones, or prompt leaks; two rejections fall back to reviewed templates and log `guardrail_blocked`.

---

## 5. Key Trade-Offs

| Decision | Chosen Approach | Trade-Off & Reversal Path |
|---|---|---|
| **Scheduler vs. Queue** | Single in-process `asyncio` loop in FastAPI lifespan backed by Postgres `poll_state` and `tms_outbox`. | Zero Redis/Celery operational overhead for a 2,000-event pilot; requires 1 web worker (`numReplicas = 1`). At scale, extract poller/outbox into worker processes using `SELECT ... FOR UPDATE SKIP LOCKED`. |
| **Database** | PostgreSQL (`asyncpg` + `JSONB`) in production; `JSON().with_variant(JSONB, "postgresql")` with `aiosqlite` in dev tests only. | Keeps test runs fast without local Docker while enforcing real Postgres migrations (`alembic`) in production. |
| **Rules-first vs. LLM-first** | Deterministic pre-checks, date/pincode validators, and reviewed templates with bounded Gemini fallback. | Slightly less conversational flair on rare phrasing, in exchange for 100% deterministic date/pincode/guardrail enforcement and `< ₹1` cost per rescued shipment. |
| **Per-key rate buckets** | In-process `BucketRegistry` capped at 24 rpm per API key with a 6-token reserve for writes/pincode checks over polling. | Isolates eval test keys from background polling on one process; multi-instance deployment requires moving bucket counters to Redis. |
| **Single deployable** | Vite builds static assets into `console/dist`, served by FastAPI alongside `/api/*`. | One URL, zero CORS issues in incognito, trivial Railway/Fly deployment. Can split to CDN + API independently later. |
| **Open console + optional admin password** | Queue, chat, and metrics load open in incognito; `OPS_PASSWORD` protects mode toggles (`shadow_mode`, `chaos_enabled`). | Evaluators are never blocked by a login wall while admin fault toggles remain protected when configured. |

---

## 6. Scaling to 2,000 D2C Brands

At full Dellivery volume (~18% COD failure across 2,000 brands, ~10,000+ daily NDRs):
1. **Horizontal outbox workers:** Run stateless FastAPI API pods (`N` replicas) separate from outbox/poller workers claiming `tms_outbox` rows via `SELECT ... FOR UPDATE SKIP LOCKED`.
2. **Distributed rate limits & locks:** Move `BucketRegistry` token buckets and `ShipmentLockRegistry` from process memory to Redis Lua scripts keyed by `tenant_key_hash`.
3. **Webhook-primary ingestion:** Register signed webhooks per tenant with a slower 5-minute reconciliation poll as a safety net for dropped webhooks.
4. **Read replica for Ops Console:** Route `app/metrics.py` aggregations and queue filter queries to a Postgres read replica, keeping write/outbox transactions isolated on primary.
