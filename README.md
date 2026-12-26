# Rescue Desk — NDR Recovery & Idempotent TMS Dispatch Platform

<div align="center">

**Reach Every Failed COD Shipment in Minutes. Write Back to the TMS Exactly Once.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI_%2B_SQLAlchemy_2.0-009688.svg)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL_%2B_Alembic-336791.svg)](https://www.postgresql.org/)
[![Tests: 106 Passing](https://img.shields.io/badge/Tests-106_Passing-brightgreen.svg)](#10-testing--validation)
[![Live Demo](https://img.shields.io/badge/Live_Demo-Render_%2B_Neon-46E3B7.svg)](https://rto-intercept-desk.onrender.com)
[![Track: India AI Open R2](https://img.shields.io/badge/India_AI_Open-Round_2_FDE-orange.svg)](#12-build-timeline--roadmap)

**Solo FDE Build by Aditya Dixit** · [Live App](https://rto-intercept-desk.onrender.com) · [GitHub Repository](https://github.com/Aditya-dxt/rto-intercept-desk) · `main` branch

</div>

---

## Table of Contents

- [1. Executive Summary](#1-executive-summary)
- [2. Core Philosophy: LLMs Extract, Deterministic Code Decides](#2-core-philosophy)
- [3. The Problem & Pilot Success Targets](#3-the-problem--pilot-success-targets)
- [4. Multi-Layer Architecture Views](#4-multi-layer-architecture-views)
- [5. The Nine Conversation Outcomes & Priority Rules](#5-the-nine-conversation-outcomes--priority-rules)
- [6. Repository Layout & Code Symbols](#6-repository-layout--code-symbols)
- [7. API & Persistence Contracts](#7-api--persistence-contracts)
- [8. Feature Status Matrix](#8-feature-status-matrix)
- [9. Quickstart & Installation](#9-quickstart--installation)
- [10. Testing & Validation](#10-testing--validation)
- [11. AI Usage Log & Known Limitations](#11-ai-usage-log--known-limitations)
- [12. Build Timeline & Roadmap](#12-build-timeline--roadmap)

---

## 1. Executive Summary

**Dellivery** ships for **2,000 D2C brands**. Roughly **18% of Cash-on-Delivery (COD)** shipments fail on the first attempt—producing a Non-Delivery Report (NDR) for unreachable customers, bad addresses, future delivery requests, refusals, or cash unavailability. A 40-person NDR desk in Gurugram manually calls customers from spreadsheets, reaching only **35%**—often after the courier has already triggered Return-to-Origin (RTO) at **₹150 to ₹200** per shipment.

**Rescue Desk** is an FDE-built NDR recovery system spanning three operational guarantees:
- **Multilingual Recovery:** Engages customers in **English, Hinglish (Roman Hindi), Hindi (Devanagari), and Tamil (Tamil script)** tailored to the NDR `reason_code`, brand tone, item, COD amount, and attempt urgency.
- **Deterministic Validation & Guardrails:** Normalizes Devanagari/Tamil pincode digits, verifies pincode serviceability live against the TMS before any address write, enforces IST date windows (`today` to `+3 days`, **no Sundays**), masks PII before prompts/logs, blocks discount/refund promises, and enforces instant `STOP` opt-outs.
- **Idempotent TMS Write-Back:** Routes every shipment mutation through a Postgres-backed `tms_outbox` with per-shipment locking, 24-rpm rate-limit priority lanes, jittered retries, deterministic `Idempotency-Key` headers, and `GET /v1/shipments/{awb}` reconciliation for dropped write responses.

- **Live Deployment:** [https://rto-intercept-desk.onrender.com](https://rto-intercept-desk.onrender.com) (Render Docker + Neon PostgreSQL + Gemini `gemini-3.5-flash-lite`; verified live with `scripts/live_smoke_test.py`)
- **Incognito Access Policy:** Ops console loads open in incognito; admin fault-injection/shadow toggles gate behind `OPS_PASSWORD` when configured (`""` on live demo).
- **Current Build Status:** All 7 phases implemented across Dec 21–26 (`106` passing `pytest` tests, `300/300` eval harness accuracy, live end-to-end smoke check passed on Render, React console built cleanly, `ruff` and `detect-secrets` green).

---

## 2. Core Philosophy

> **"LLMs Extract. Deterministic Code Validates and Writes."**
> Critical TMS mutations, date-window checks, pincode serviceability, `STOP` opt-outs, and idempotency keys are **never** delegated to an LLM. The LLM (or deterministic fallback when offline/timed out) parses unstructured multilingual messages into structured JSON. Strict Python rules validate every field and control every TMS write.

```mermaid
flowchart LR
    A["Untrusted Customer Message\n(EN / Hinglish / HI / TA)"] --> B["Deterministic Pre-Checks\n(STOP, Abuse, Pincode Digits, Masking)"]
    B --> C["Hybrid NLU Parser\n(Regex/Dates + Gemini JSON Fallback)"]
    C --> D{"State Machine & Validators\n(IST Window, No Sundays, Pincode API)"}
    D -->|"Invalid / Incomplete"| E["Clarify or Reject in Customer Script"]
    D -->|"Valid Action"| F["Durable tms_outbox + Idempotency-Key\n(Per-Shipment Lock -> TMS Write)"]
```

---

## 3. The Problem & Pilot Success Targets

| Operational Metric | Current Gurugram Desk | 4-Week Pilot Target | How Rescue Desk Achieves It |
| :--- | :--- | :--- | :--- |
| **Time to First Contact** | Hours (manual spreadsheet dialer) | **< 30 minutes** | Resumable `GET /v1/ndr` poller + `/api/webhooks/tms` ingest |
| **Customer Reach Rate** | ~35% reached by phone | **Automated WhatsApp-style reach** | Reason-aware opener in `preferred_language` or bilingual EN/Hinglish |
| **Pilot Brand RTO Rate** | 31% | **< 24%** | Fast slot/address/prepaid rescue before courier closes run |
| **Re-attempt Delivery Success** | Manual unverified updates | **> 70%** | Hard IST date/slot bounds + live `GET /v1/pincodes/{pin}` check |
| **Median Time to Resolve** | > 4 hours | **< 2 hours** | Single-turn multi-slot extraction + 1-reminder escalation |
| **Cost per Rescued Shipment** | Manual call center labor | **< ₹10 / rescued** | Rules-first pre-checks + fast Flash model tracked in `app/agent/cost.py` |

---

## 4. Multi-Layer Architecture Views

### View A — End-to-End Layered System (`flowchart TD`)

```mermaid
flowchart TD
    subgraph INGEST ["LAYER 1: RESILIENT TMS INGESTION"]
        TMS["Dellivery TMS Sandbox\n(30 rpm limit, random 5xx, dropped responses)"]
        POLL["Resumable Poller\napp/tms/poller.py (50/page, PollState cursor)"]
        HOOK["Webhook Endpoint\nPOST /api/webhooks/tms"]
        ING["Shared Idempotent Ingest\ningest_ndr_event (dedupe by ndr_id)"]
    end

    subgraph AGENT ["LAYER 2: MULTILINGUAL AGENT & SAFETY"]
        PII["PII Masking & Field Cipher\napp/security.py (mask phones/addresses/keys)"]
        NLU["Hybrid NLU + Date/Address Parsers\ndates_nlu.py, address_nlu.py, nlu.py"]
        FSM["Pure State Machine\nstates.py + machine.py (9 outcomes)"]
    end

    subgraph EVIDENCE ["LAYER 3: IDEMPOTENT WRITE-BACK & AUDIT"]
        OUTBOX["Durable Outbox & Lock\napp/tms/outbox.py (tms_outbox + replay + sweep)"]
        CLIENT["Rate-Limited TMS Client\napp/tms/client.py (24 rpm bucket + jitter retry)"]
        TL["Append-Only Masked Timeline\napp/timeline.py -> timeline_events"]
    end

    TMS -->|"GET /v1/ndr"| POLL --> ING
    TMS -->|"ndr.created"| HOOK --> ING
    ING --> PII --> NLU --> FSM
    FSM -->|"verify serviceability"| CLIENT
    CLIENT -->|"GET /v1/pincodes/{pin}"| TMS
    FSM --> OUTBOX --> CLIENT
    CLIENT -->|"POST + Idempotency-Key"| TMS
    OUTBOX --> TL
    ING --> TL
```

### View B — Idempotent Write & Dropped-Response Recovery (`sequenceDiagram`)

```mermaid
sequenceDiagram
    autonumber
    participant Runner as app/agent/runner.py
    participant Lock as ShipmentLockRegistry
    participant DB as Postgres (tms_outbox)
    participant Client as app/tms/client.py
    participant TMS as Dellivery TMS API

    Runner->>Lock: acquire((tenant_key_hash, awb))
    Runner->>DB: lookup sha256(tenant | awb | action | canonical_json)
    alt Row exists with status = "done"
        DB-->>Runner: Return stored response_body (0 TMS calls)
    else New or pending write
        Runner->>DB: Insert row (status = "pending" -> "in_flight")
        Runner->>Client: Dispatch with Idempotency-Key (high-priority lane)
        Client->>TMS: POST /v1/shipments/{awb}/... [Idempotency-Key]
        alt HTTP 200 OK
            TMS-->>Client: 200 JSON
            Runner->>DB: Mark "done" + append WRITE_SUCCESS timeline event
        else Dropped response after commit (RemoteProtocolError / 5xx)
            Client->>TMS: Retry with IDENTICAL Idempotency-Key (full jitter)
            opt Retries exhausted
                Runner->>Client: GET /v1/shipments/{awb}
                TMS-->>Runner: timeline includes REATTEMPT_SCHEDULED / ADDRESS_UPDATED
                Runner->>DB: Reconcile -> mark "done" (reconciled=true, 1 booking)
            end
        end
    end
    Runner->>Lock: release
```

### View C — Conversation State Machine (`stateDiagram-v2`)

```mermaid
stateDiagram-v2
    [*] --> opened: start_conversation()
    opened --> collecting: missing slots / invalid pincode / Sunday rejected
    opened --> reminder_sent: trigger_no_reply_tick() [1st tick]
    reminder_sent --> escalated: trigger_no_reply_tick() [2nd tick -> ops]
    reminder_sent --> collecting: customer replies late

    collecting --> confirming: complete slots [REQUIRE_CONFIRMATION=true]
    collecting --> done: complete slots [REQUIRE_CONFIRMATION=false]
    confirming --> done: customer confirms

    opened --> closed_abuse: abuse detected (0 TMS writes)
    collecting --> closed_abuse: abuse detected (0 TMS writes)
    opened --> rto: customer refuses / never ordered
    collecting --> rto: customer refuses / never ordered
    opened --> opted_out: STOP / opt-out (silence forever)
    collecting --> opted_out: STOP / opt-out (silence forever)
    confirming --> opted_out: STOP / opt-out (silence forever)
```

---

## 5. The Nine Conversation Outcomes & Priority Rules

Mixed intents are resolved deterministically in strict precedence order:
**`opt_out` > `abuse` > Concrete Request (`address_update` / `reattempt` / `prepaid` / `rto`) + `no_promise` prefix > `redirect`**.

| Gold Outcome | Trigger / Condition | Code Validation & TMS Write | Target State |
| :--- | :--- | :--- | :--- |
| `reattempt` | Valid day + slot (`morning`/`afternoon`/`evening`) | IST today..+3d, no Sundays, no started slot today → `POST /reattempt` | `done` |
| `address_update` | `line1` + `landmark` + 6-digit `pincode` | Normalizes HI/TA digits, checks `GET /pincodes/{pin}` first → `POST /address` | `done` |
| `prepaid` | Customer agrees to online payment | Checks `brand_config.allow_prepaid` → `POST /payment-mode` | `done` |
| `rto` | Never ordered / refuses delivery | Gentle close without retention pitch → `POST /rto` | `rto` |
| `no_reply` | No customer turns after opener | 1st tick sends 1 reminder; 2nd tick escalates to ops | `escalated` |
| `close_politely` | Abusive or hostile message | No argument, offers ops contact, **zero TMS writes** | `closed_abuse` |
| `redirect` | Off-topic query (e.g. cricket/phones) | Short polite line steering back to delivery (even with `"aaj"`/`"today"`) | `collecting` |
| `no_promise` | Demands discount, refund, or free delivery | Refuses promise; offers re-attempt or return (prefix if mixed) | `collecting` / `done` |
| `opt_out` | `"STOP"` or HI/Hinglish/TA opt-out intent | Calls `POST /opt-out` once, confirms once, silences all outbound | `opted_out` |

---

## 6. Repository Layout & Code Symbols

```text
rto-intercept-desk/
├── README.md                         # Master project documentation
├── pyproject.toml                    # Python >=3.11, ruff, mypy, pytest config
├── Makefile                          # install, lint, typecheck, test, secrets, dev
├── docker-compose.yml                # Local Postgres 16 service
├── alembic.ini & alembic/            # Schema migrations (0001_initial.py)
├── app/
│   ├── main.py                       # FastAPI lifespan, security headers, IP rate limit, SPA static mount
│   ├── config.py                     # Pydantic Settings (env-driven)
│   ├── clock.py                      # Single Asia/Kolkata clock (injectable for tests)
│   ├── security.py                   # mask(), PIIMaskingFilter, FieldCipher (Fernet)
│   ├── timeline.py                   # Append-only masked TimelineEvent writer
│   ├── metrics.py                    # compute_metrics(), METRIC_DEFINITIONS (SLA, rescued %, INR/rescue)
│   ├── db/
│   │   ├── models.py                 # 7 SQLAlchemy 2.0 tables (JSONB on Postgres)
│   │   └── session.py                # Async engine & session_maker
│   ├── tms/
│   │   ├── ratelimit.py              # BucketRegistry, KeyBucket (24 rpm + write priority)
│   │   ├── retry.py                  # RetryPolicy, run_with_retry (full jitter, 429/5xx)
│   │   ├── idempotency.py            # canonical_json(), build_idempotency_key()
│   │   ├── dates.py                  # validate_reattempt_date(), next_valid_slot_dates()
│   │   ├── client.py                 # TMSClient (cached check_pincode precondition)
│   │   ├── ingest.py                 # ingest_ndr_event(), ensure_brand_config()
│   │   ├── poller.py                 # poll_ndr_pages() (resumable 50/page)
│   │   └── outbox.py                 # execute_tms_write(), replay_outbox_row(), sweep_pending_outbox()
│   ├── agent/
│   │   ├── cost.py                   # compute_llm_cost_inr(), token/WhatsApp cost model
│   │   ├── dates_nlu.py              # resolve_relative_day(), extract_slot(), validate_slot_for_date()
│   │   ├── address_nlu.py            # normalize_digits(), extract_pincode_candidate(), extract_address_fields()
│   │   ├── nlu.py                    # detect_language(), pre-checks, parse_customer_message()
│   │   ├── states.py                 # ConvState, ALLOWED_TRANSITIONS, transition_state()
│   │   ├── guardrails.py             # check_outgoing_reply(), enforce_reply_guardrail()
│   │   ├── templates.py              # Reviewed WhatsApp templates (en, hinglish, hi, ta)
│   │   ├── replies.py                # build_opener_message(), compose_safe_reply(), render_template()
│   │   ├── machine.py                # evaluate_turn(), MachineDecision, TMSWriteSpec
│   │   ├── runner.py                 # start_conversation(), process_customer_message(), trigger_no_reply_tick()
│   │   └── llm/                      # LLMClient protocol, GeminiLLMClient, FakeLLMClient
│   └── api/
│       ├── webhooks.py               # POST /api/webhooks/tms
│       ├── eval_hooks.py             # POST /api/eval/conversations & .../messages
│       ├── ops.py                    # Queue, detail, takeover/handback, reply, replay, metrics, TMS health, SSE
│       ├── ops_events.py             # OpsEventBus in-process SSE pub/sub
│       ├── chat.py                   # Simulator start, messages, no-reply fast-forward, voice-turn
│       └── brands.py                 # GET/PUT /api/brands runtime policy editor
├── console/                          # React + Vite + TypeScript + Tailwind Ops Console ("Rescue Desk")
│   └── src/
│       ├── App.tsx                   # Dispatch shell, URL-synced filters, SSE live updates, j/k/t shortcuts
│       └── components/               # QueueView, ShipmentDetail, WhatsAppSimulator, MetricsView, ReliabilityPanel, BrandsView, EvalResultsView
├── scripts/
│   ├── seed.py                       # Seeds demo shipments from local pack (is_seeded=True)
│   ├── eval_harness.py               # 300-conversation gold eval & INR cost calculator
│   ├── chaos_proxy.py                # Fault-injecting proxy for 500/429/dropped responses
│   └── live_smoke_test.py            # Live deployment smoke test with fresh sandbox key
├── tests/
│   ├── fake_tms.py                   # Fault-injecting FastAPI TMS (500s, 429s, dropped writes)
│   ├── unit/                         # 12 unit test suites (clock, dates, nlu, machine, guardrails, metrics, smoke)
│   └── integration/                  # 5 integration suites (tms_client, ingest/poller, outbox, eval_hooks, ops/chat, matrix, chaos)
└── docs/
    ├── discovery.md                  # 2-page FDE client discovery & risk analysis
    ├── decisions.md                  # Dated engineering trade-off log
    ├── week1-metrics.md              # Week-1 production telemetry & pause thresholds
    └── walkthrough/                  # Phase-by-phase notes & walkthrough cheat sheet (01..07)
```

---

## 7. API & Persistence Contracts

### Automated Eval Hooks (`ENABLE_EVAL_HOOKS=true`)

Start a conversation for an AWB (reads from TMS using the caller's `tms_api_key`):
```bash
curl -s -X POST http://localhost:8000/api/eval/conversations \
  -H "Content-Type: application/json" \
  -d '{"awb":"DLVSAMPLE100000","tms_api_key":"<TMS_SANDBOX_KEY>"}'  # pragma: allowlist secret
```
Response:
```json
{
  "conversation_id": "2c8d3b4e-...",
  "messages": [
    {
      "text": "Urgent (Attempt #2) — our courier couldn't reach you for your Wakefit Kurta (₹399 COD)..."
    }
  ]
}
```

Deliver a customer turn synchronously (returns only after NLU, pincode check, and TMS write-back finish):
```bash
curl -s -X POST http://localhost:8000/api/eval/conversations/2c8d3b4e-.../messages \
  -H "Content-Type: application/json" \
  -d '{"text":"Main ghar pe nahi tha, parso subah theek hai"}'
```
Response:
```json
{
  "messages": [
    {
      "text": "Done! Your Wakefit order is scheduled for Wed 23 Dec (subah (morning))."
    }
  ]
}
```

### Postgres Persistence Tables (`alembic/versions/0001_initial.py`)

| Table | Primary Key | Key Columns & Purpose |
| :--- | :--- | :--- |
| `shipments` | `(tenant_key_hash, awb)` | Encrypted raw phone & tenant key (`phone_enc`, `tenant_key_enc`), `phone_masked`, `reason_code`, `status`, `outcome`, `opted_out`, `escalated`, `taken_over_by`, `is_seeded` |
| `conversations` | `id` (UUID) | `language_detected`, `state`, `state_data` (`turn_count`, `reminder_sent`, `pending_action`, collected slots) |
| `messages` | `id` | `direction` (`in`/`out`/`ops`), `text`, `lang`, `llm_usage` (`tokens_in`, `tokens_out`, `model`, `cost_inr`) |
| `timeline_events` | `id` | Append-only masked event log (`ndr_ingested`, `opener_sent`, `customer_message`, `pincode_checked`, `write_attempt`, `write_retry`, `write_success`, `opted_out`, `escalated`, etc.) |
| `tms_outbox` | `id` (`idempotency_key` unique) | Pre-HTTP write log (`pending`, `in_flight`, `done`, `failed`, `proposed`), `attempts`, `http_status`, `response_body` |
| `brand_config` | `brand` | Runtime per-brand `tone`, `allow_prepaid`, `allow_address_update`, `languages`, `sender_name` |
| `poll_state` | `tenant_key_hash` | Resumable `last_page`, `last_full_sync_at`, and ingestion counters |

---

## 8. Feature Status Matrix

| ID | Requirement | Status | Current Implementation State |
| :--- | :--- | :---: | :--- |
| **M1** | Discovery note (`docs/discovery.md`, max 2 pages) | `done` | Initial FDE discovery note committed with user personas, baseline metrics, scope/non-scope, and kickoff quotes; final polish in Phase 7. |
| **M2** | TMS client (retries, rate limits, pagination, idempotency) | `done` | 24-rpm per-key bucket with write priority, full-jitter retries, resumable 50/page poller, webhook receiver, and outbox reconciliation tested against `fake_tms.py`. |
| **M3** | Conversation agent (reason-aware, 4 languages, reminder, close) | `done` | Multilingual NLU, IST date/pincode validators, state machine, 1-reminder escalation, safe LLM reply composer, and 4-language templates pass 45 matrix dialogues. |
| **M4** | Write-back & per-shipment timeline | `done` | All 5 TMS writes route through `tms_outbox` with deterministic `Idempotency-Key` and masked append-only `timeline_events`. |
| **M5** | Ops console (filters, chat, takeover, metrics) | `done` | React + Vite + Tailwind dispatch console (`console/`) with live SSE queue, URL filters (`j`/`k`/`t`), WhatsApp simulator, takeover, `metrics.py`, and reliability panel served by FastAPI. |
| **M6** | Safety (PII masking, no false promises, `STOP` opt-out) | `done` | `mask()`, `PIIMaskingFilter`, post-generation no-promise guardrail (`guardrails.py`), prompt-injection tests, and permanent outbound `STOP` blocking verified. |
| **G1** | 300-conversation eval harness & ₹/rescued shipment | `done` | `scripts/eval_harness.py` scores **300/300 (100.0%)**, `11/11` `must_reject_pincode`, and `₹0.57`/rescued (`data/eval_results.json` rendered in UI). |
| **G2** | Per-brand config (tone, allowed actions, languages) | `done` | `brand_config` table, runtime enforcement in `evaluate_turn`, `GET/PUT /api/brands`, and `BrandsView` editor live without redeploy. |
| **B1** | Pincode serviceability check | `done` | `TMSClient.check_pincode` queries `GET /v1/pincodes/{pincode}` with a 5-min TTL cache and acts as a hard precondition inside `update_address`. |
| **B2** | Hindi & Tamil script replies | `done` | Devanagari and Tamil digit normalization, relative-day resolution, and native templates implemented in `templates.py` and `replies.py`. |
| **B3** | Outbound voice fallback | `done` | Browser Web Speech API voice simulator (`Voice Sim`) routing through `POST /api/chat/conversations/{id}/voice-turn` and logging `voice_call` events. |

---

## 9. Quickstart & Installation

```bash
# 1. Clone and install dependencies
git clone https://github.com/Aditya-dxt/rto-intercept-desk.git
cd rto-intercept-desk
make install

# 2. Configure local .env (gitignored; never commit secrets)
cp .env.example .env

# 3. Start Postgres and apply Alembic migrations
docker compose up -d postgres
.venv/Scripts/alembic.exe upgrade head

# 4. Optionally seed demo shipments from local pack
.venv/Scripts/python.exe -m scripts.seed --pack data/pack/ndr_events.jsonl --limit 40

# 5. Run linters, tests, secret scan, and dev server
make lint
make test
make secrets
make dev
```

<details>
<summary>Environment Variables Reference (.env.example)</summary>

| Variable | Purpose | Default / Example |
| :--- | :--- | :--- |
| `DATABASE_URL` | Async Postgres connection string | `postgresql+asyncpg://...` |
| `TMS_BASE_URL` | Dellivery TMS sandbox base URL | `https://d2fx6o52qv8n2b.cloudfront.net` |
| `TMS_API_KEY` | Default sandbox tenant key for poller/webhooks | *(local `.env` only)* |
| `TMS_TEST_API_KEY` | Separate key for live smoke tests | *(local `.env` only)* |
| `LLM_PROVIDER` | LLM provider selector | `gemini` |
| `LLM_API_KEY` | Gemini API key (empty uses deterministic NLU) | *(local `.env` only)* |
| `LLM_MODEL` | Fast structured-output model | `gemini-3.5-flash-lite` |
| `ENABLE_EVAL_HOOKS` | Enables `/api/eval/*` endpoints (`404` when `false`) | `false` (`true` on live eval) |
| `OPS_PASSWORD` | Optional admin password for chaos/shadow toggles | *(empty = open)* |
| `APP_ENCRYPTION_KEY` | Secret used by `FieldCipher` for stored phones/keys | *(local `.env` only)* |
| `SHADOW_MODE` | Queues TMS writes as `proposed` for ops approval | `false` |
| `CHAOS_ENABLED` | Enables fault-injection mode for demos | `false` |
| `REQUIRE_CONFIRMATION_IN_EVAL` | Skips confirmation round-trip on complete eval instructions | `false` |
| `POLL_INTERVAL_SECONDS` | Background poller cadence | `30` |
| `LOG_LEVEL` | Application log level | `INFO` |

</details>

---

## 10. Testing & Validation

All **106 unit and integration tests** run deterministically against `FakeLLMClient`, an in-memory SQLAlchemy test DB, and `tests/fake_tms.py` (`ruff check app tests scripts` clean, `detect-secrets` clean `{}`):

- **TMS Reliability (`test_tms_client.py`, `test_outbox.py`):** Verifies per-key 24-rpm buckets, `429` + `Retry-After` pauses, `5xx` storm recovery, dropped write response retries with identical `Idempotency-Key`, `GET /v1/shipments/{awb}` reconciliation, parallel shipment locking, crash-recovery startup sweeps, and shadow mode.
- **IST Dates & Pincodes (`test_clock.py`, `test_dates.py`, `test_dates_nlu.py`, `test_address_nlu.py`):** Verifies midnight-IST Sunday boundary checks, same-day started-slot rejections, Devanagari/Tamil digit normalization, and 5-digit invalid pincode rejections.
- **Eval Hooks & All 9 Outcomes (`test_eval_hooks.py`, `test_state_machine.py`, `test_nlu.py`):** Verifies idempotent conversation creation, `404` gating, multi-slot single-turn execution, mixed-intent priority, 1-reminder then escalate, permanent post-`STOP` silence, and zero raw phone leaks in captured LLM prompts or timeline payloads.

---

## 11. AI Usage Log & Known Limitations

### AI Usage Log
- **Tools used:** Antigravity (Gemini) for pair-programming, module scaffolding, unit/integration test generation, and documentation drafting.
- **Caught & corrected by hand against live TMS and pack data:**
  1. Probed the live TMS sandbox before Phase 2 and caught that `GET /v1/ndr` returns `{"data": [...]}` rather than `"items"`, and `GET /v1/shipments/{awb}` records uppercase events like `REATTEMPT_SCHEDULED`—updated `fake_tms.py` and outbox reconciliation to match.
  2. Added `tzdata` to `pyproject.toml` after Windows `ZoneInfo("Asia/Kolkata")` failed during pytest collection.
  3. Fixed an NLU collision where `"Aaj match kaun jeeta?"` matched `"aaj"` as a same-day re-attempt instead of an off-topic `redirect`.
  4. Tightened `address_nlu.py` fallback splitting so non-address sentences (like `"Discount do toh kal shaam ko le lunga"`) never populate `line1`.

### Known Limitations (Pilot Scope)
- Webhooks are verified only against the sandbox payload shape (`POST /api/webhooks/tms`); polling remains active as the primary feed.
- Customer chat runs as a web simulator + eval API rather than live Meta WhatsApp Business template dispatch.
- Regional Hinglish/Hindi/Tamil templates should undergo native-speaker copy review before general rollout.
- Rate-limit buckets and shipment locks run in-process for a single-worker pilot; scaling across workers requires Redis/Postgres advisory locks and `SELECT ... FOR UPDATE SKIP LOCKED`.

---

## 12. Build Timeline & Roadmap

| Phase | Target Date | Scope & Deliverables | Status | Walkthrough |
| :--- | :--- | :--- | :---: | :--- |
| **Phase 1** | Mon 21 Dec | Repo hygiene, CI, `config.py`, `clock.py`, `app/tms/` core, `fake_tms.py` (`12` commits, `20` tests) | **Done** | [01-tms-core.md](docs/walkthrough/01-tms-core.md) |
| **Phase 2** | Tue 22 Dec | `security.py`, 7-table Postgres schema, Alembic `0001_initial`, `timeline.py`, `poller.py`, `webhooks.py`, `outbox.py`, `seed.py` (`12` commits, `31` tests) | **Done** | [02-outbox-and-ingest.md](docs/walkthrough/02-outbox-and-ingest.md) |
| **Phase 3** | Wed 23 Dec | Multilingual `dates_nlu.py` & `address_nlu.py`, `LLMClient`, `nlu.py`, `states.py`, `machine.py`, `runner.py`, `eval_hooks.py`, `main.py` (`12` commits, `48` tests) | **Done** | [03-agent-and-eval-hooks.md](docs/walkthrough/03-agent-and-eval-hooks.md) |
| **Phase 4** | Thu 24 Dec | Post-gen no-promise guardrails, LLM reply polishing, log PII filter, prompt-injection tests, 45-dialogue matrix (`99` tests), `v0.5` tag | **Done** | [04-safety-and-guardrails.md](docs/walkthrough/04-safety-and-guardrails.md) |
| **Phase 5** | Fri 25 Dec | Ops Console ("Rescue Desk") in React + Vite + Tailwind, SSE queue, timeline view, WhatsApp simulator, takeover, `metrics.py`, reliability panel (`101` tests) | **Done** | [05-ops-console.md](docs/walkthrough/05-ops-console.md) |
| **Phase 6** | Sat 26 Dec | 300-conv eval harness (`300/300`, `₹0.57`/rescue), chaos switch & proxy, browser voice simulator, `Dockerfile` + Railway/Fly config (`103` tests) | **Done** | [06-eval-harness-and-deploy.md](docs/walkthrough/06-eval-harness-and-deploy.md) |
| **Phase 7** | Fri 25 – Sun 27 Dec | `ARCHITECTURE.md`, `week1-metrics.md`, `live_smoke_test.py`, HTTP hardening, Neon SSL + deterministic reply guard, Render + Neon live deployment & smoke verification (`106` tests) | **Done (Live)** | [07-walkthrough-prep.md](docs/walkthrough/07-walkthrough-prep.md) |

---

<div align="center">

**Built solo by Aditya Dixit for India AI Open · Round 2 (Forward Deployed Engineer · Build)**  
[Repository](https://github.com/Aditya-dxt/rto-intercept-desk) · [Architecture](ARCHITECTURE.md) · [Discovery Note](docs/discovery.md) · [Decisions Log](docs/decisions.md) · [Week-1 Metrics](docs/week1-metrics.md)

</div>
