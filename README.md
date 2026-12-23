# Rescue Desk — NDR recovery for Dellivery

WhatsApp-style AI delivery recovery agent, idempotent TMS write-back pipeline, and Gurugram ops console built for Dellivery COD non-delivery reports (NDRs).

- **Live URL:** Pending Phase 6 deployment (target: always-on instance live until 31 Jan)
- **Incognito / Test Access:** Ops console will load open in incognito; admin controls (`CHAOS_ENABLED`, `SHADOW_MODE`) gate behind `OPS_PASSWORD` when set.
- **Repo Status:** Phases 1–3 complete (`36` commits across Dec 21–23, `48` passing `pytest` tests, `ruff` and `detect-secrets` green).

---

## 1. System Architecture

The core design rule is strict separation between extraction and execution: **the LLM never decides what gets written to the TMS.** Code normalizes scripts, enforces IST dates and no-Sunday bounds, checks live pincode serviceability, masks PII before prompts and logs, and writes through a Postgres-backed `tms_outbox`.

```mermaid
flowchart LR
    TMS["Dellivery TMS Sandbox\n(30 rpm, flaky 5xx, dropped writes)"]
    POLLER["Resumable Poller\n(poll_ndr_pages, 50/page)"]
    HOOK["Webhook Receiver\n(POST /api/webhooks/tms)"]
    INGEST["Shared Ingest\n(ingest_ndr_event, dedupe by ndr_id)"]
    DB[("Postgres\n7 tables via Alembic")]

    CHAT["Customer Channel\n(Eval Hooks + Simulator)"]
    PII["PII Masker & Pre-Checks\n(mask, STOP, abuse, pincode digits)"]
    NLU["Hybrid NLU\n(deterministic + Gemini fallback)"]
    FSM["State Machine & Validators\n(evaluate_turn, IST clock, Sunday check)"]
    OUTBOX["Durable Outbox\n(execute_tms_write + Idempotency-Key)"]
    CLIENT["TMS Client\n(24 rpm bucket, write priority, jitter retry)"]

    TMS -->|"GET /v1/ndr"| POLLER
    TMS -->|"ndr.created"| HOOK
    POLLER --> INGEST
    HOOK --> INGEST
    INGEST --> DB

    CHAT --> PII --> NLU --> FSM
    FSM -->|"verify first"| CLIENT
    CLIENT -->|"GET /v1/pincodes/{pin}"| TMS
    FSM --> OUTBOX --> CLIENT
    CLIENT -->|"POST + Idempotency-Key"| TMS
    OUTBOX --> DB
```

### Idempotent Write & Dropped-Response Recovery

```mermaid
sequenceDiagram
    participant Runner as agent/runner.py
    participant Lock as ShipmentLockRegistry
    participant DB as Postgres (tms_outbox)
    participant TMS as Dellivery TMS API

    Runner->>Lock: acquire((tenant_hash, awb))
    Runner->>DB: lookup idempotency_key = sha256(tenant|awb|action|params)
    alt row exists with status = "done"
        DB-->>Runner: return cached response_body (0 TMS calls)
    else new or pending row
        Runner->>DB: insert row (status = "pending" -> "in_flight")
        Runner->>TMS: POST /v1/shipments/{awb}/... [Idempotency-Key]
        alt HTTP 200 OK
            TMS-->>Runner: response_body
            Runner->>DB: mark "done" + append WRITE_SUCCESS timeline event
        else Response dropped after commit (RemoteProtocolError / 5xx)
            Runner->>TMS: retry with SAME Idempotency-Key (full jitter backoff)
            opt retries exhausted
                Runner->>TMS: GET /v1/shipments/{awb}
                TMS-->>Runner: timeline includes REATTEMPT_SCHEDULED / ADDRESS_UPDATED
                Runner->>DB: reconcile -> mark "done" (no double booking)
            end
        end
    end
    Runner->>Lock: release
```

### Conversation State Machine (`app/agent/states.py`)

```mermaid
stateDiagram-v2
    [*] --> opened: start_conversation()
    opened --> collecting: missing slots / invalid pincode / Sunday rejected
    opened --> reminder_sent: trigger_no_reply_tick() [1st tick]
    reminder_sent --> escalated: trigger_no_reply_tick() [2nd tick]
    reminder_sent --> collecting: customer replies late
    collecting --> confirming: slots complete [REQUIRE_CONFIRMATION=true]
    collecting --> done: slots complete [REQUIRE_CONFIRMATION=false]
    confirming --> done: customer confirms
    opened --> closed_abuse: abuse detected (0 TMS writes)
    collecting --> closed_abuse: abuse detected (0 TMS writes)
    opened --> rto: customer insists cancel / not ordered
    collecting --> rto: customer insists cancel / not ordered
    opened --> opted_out: STOP / opt-out in 4 scripts (silence forever)
    collecting --> opted_out: STOP / opt-out in 4 scripts (silence forever)
    confirming --> opted_out: STOP / opt-out in 4 scripts (silence forever)
```

---

## 2. Package Map & Key Symbols

| Module | Purpose | Key Symbols |
|---|---|---|
| `app/config.py` | Env-driven runtime settings | `Settings`, `get_settings` |
| `app/clock.py` | Single `Asia/Kolkata` time source | `Clock`, `now_ist`, `today_ist` |
| `app/security.py` | PII masking & field encryption at rest | `mask`, `mask_text`, `mask_phone`, `FieldCipher` |
| `app/timeline.py` | Append-only masked shipment timeline | `TimelineActor`, `TimelineType`, `record_timeline_event`, `list_timeline_events` |
| `app/db/models.py` | SQLAlchemy 2.0 Postgres models | `Shipment`, `Conversation`, `Message`, `TimelineEvent`, `TMSOutbox`, `BrandConfig`, `PollState` |
| `app/db/session.py` | Async engine & session factory | `normalize_async_database_url`, `create_engine_and_sessionmaker` |
| `app/tms/ratelimit.py` | Per-key 24 rpm bucket + write lane | `BucketRegistry`, `KeyBucket`, `key_fingerprint` |
| `app/tms/retry.py` | Jittered backoff on `429`/`5xx`/drops | `RetryPolicy`, `run_with_retry`, `NonRetryableTMSError`, `RetryExhaustedError` |
| `app/tms/idempotency.py` | Deterministic `Idempotency-Key` builder | `canonical_json`, `build_idempotency_key` |
| `app/tms/dates.py` | IST today..+3d & no-Sunday gate | `validate_reattempt_date`, `next_valid_slot_dates`, `validate_slot`, `InvalidReattemptError` |
| `app/tms/client.py` | Sole `httpx` gateway to TMS API | `TMSClient`, `PincodeNotServiceableError` |
| `app/tms/ingest.py` | Shared idempotent NDR ingestion | `ingest_ndr_event`, `ensure_brand_config`, `tenant_hash` |
| `app/tms/poller.py` | Resumable paginated NDR poller | `poll_ndr_pages`, `PollResult` |
| `app/tms/outbox.py` | Outbox lock, reconciliation & sweep | `ShipmentLockRegistry`, `execute_tms_write`, `replay_outbox_row`, `sweep_pending_outbox` |
| `app/agent/dates_nlu.py` | EN/Hinglish/HI/TA relative-day & slot NLU | `resolve_relative_day`, `extract_slot`, `validate_slot_for_date` |
| `app/agent/address_nlu.py` | Address parser + HI/TA digit normalization | `normalize_digits`, `extract_pincode_candidate`, `extract_address_fields` |
| `app/agent/llm/` | Provider-agnostic LLM client & fake | `LLMClient`, `GeminiLLMClient`, `FakeLLMClient`, `build_llm_client` |
| `app/agent/cost.py` | Token & WhatsApp INR cost model | `UsageCost`, `compute_llm_cost_inr` |
| `app/agent/nlu.py` | Pre-checks + hybrid NLU merge | `detect_language`, `is_opt_out`, `is_abuse`, `is_promise_demand`, `parse_customer_message` |
| `app/agent/states.py` | Explicit state transition table | `ConvState`, `transition_state`, `InvalidStateTransitionError` |
| `app/agent/replies.py` | Tailored openers & 4-script templates | `build_opener_message`, `render_template` |
| `app/agent/machine.py` | Pure turn evaluation & priority rules | `evaluate_turn`, `MachineDecision`, `TMSWriteSpec` |
| `app/agent/runner.py` | Synchronous turn & reminder runner | `start_conversation`, `process_customer_message`, `trigger_no_reply_tick` |
| `app/api/webhooks.py` | `POST /api/webhooks/tms` | `receive_tms_webhook`, `TMSWebhookPayload` |
| `app/api/eval_hooks.py` | Automated test endpoints | `create_eval_conversation`, `send_eval_message` |
| `app/main.py` | FastAPI lifespan, poller & health | `create_app` |
| `scripts/seed.py` | Demo pack loader (`is_seeded=True`) | `seed_from_pack` |
| `tests/fake_tms.py` | Fault-injecting FastAPI TMS double | `FakeTMSState`, `create_fake_tms_app` |

---

## 3. Phase Timeline & Build Schedule (Dec 21 – Dec 27)

| Phase | Target Date | Scope & Key Deliverables | Status | Walkthrough Note |
|---|---|---|---|---|
| **Phase 1** | Mon 21 Dec | Repo hygiene, CI, `config.py`, `clock.py`, `app/tms/` (`ratelimit`, `retry`, `idempotency`, `dates`, `client`), `fake_tms.py`, 20 tests | **Done** (`12` commits) | [01-tms-core.md](docs/walkthrough/01-tms-core.md) |
| **Phase 2** | Tue 22 Dec | `security.py`, Postgres models (`7` tables), Alembic `0001_initial`, `timeline.py`, `ingest.py`, `poller.py`, `webhooks.py`, `outbox.py`, `seed.py`, 31 tests | **Done** (`12` commits) | [02-outbox-and-ingest.md](docs/walkthrough/02-outbox-and-ingest.md) |
| **Phase 3** | Wed 23 Dec | `dates_nlu.py`, `address_nlu.py`, `LLMClient` (Gemini + Fake), `cost.py`, `nlu.py`, `states.py`, `templates.py`, `machine.py`, `runner.py`, `eval_hooks.py`, `main.py`, 48 tests | **Done** (`12` commits) | [03-agent-and-eval-hooks.md](docs/walkthrough/03-agent-and-eval-hooks.md) |
| **Phase 4** | Thu 24 Dec | Post-gen no-promise guardrails, LLM reply polishing, prompt-injection tests, 40+ scripted multilingual matrix, `v0.5` tag | **Planned** | — |
| **Phase 5** | Fri 25 Dec | Ops Console ("Rescue Desk") in React + Vite + Tailwind, SSE queue, timeline view, WhatsApp simulator, human takeover, `metrics.py`, reliability panel | **Planned** | — |
| **Phase 6** | Sat 26 Dec | Per-brand config UI, 300-conversation eval harness + ₹/rescue report, chaos switch & replay button, `Dockerfile`, live deployment | **Planned** | — |
| **Phase 7** | Sun 27 Dec | Top harness failure fixes, `ARCHITECTURE.md`, finalized 2-page `docs/discovery.md`, `docs/week1-metrics.md`, incognito live smoke tests, `v1.0` tag | **Planned** | — |

---

## 4. Feature Status Matrix

| ID | Requirement | Status | Honest Current State |
|---|---|---|---|
| **M1** | Discovery note (`docs/discovery.md`, max 2 pages) | `done` | Initial FDE discovery note committed with user personas, baseline metrics, scope/non-scope, and kickoff quotes; final polish in Phase 7. |
| **M2** | TMS client (retries, rate limits, pagination, idempotency) | `done` | 24-rpm per-key bucket with write priority, full-jitter retries, resumable 50/page poller, webhook receiver, and outbox reconciliation tested against `fake_tms.py`. |
| **M3** | Conversation agent (reason-aware, 4 languages, reminder, close) | `partial` | Multilingual NLU, IST date/pincode validators, deterministic state machine, 1-reminder escalation, and 4-language templates pass 48 tests; post-gen guardrail & LLM reply polishing land in Phase 4. |
| **M4** | Write-back & per-shipment timeline | `done` | All 5 TMS writes route through `tms_outbox` with deterministic `Idempotency-Key` and masked append-only `timeline_events`. |
| **M5** | Ops console (filters, chat, takeover, metrics) | `not done` | Scheduled for Phase 5 (`console/` React + Vite UI, SSE queue, human takeover, `metrics.py`, reliability panel). |
| **M6** | Safety (PII masking, no false promises, `STOP` opt-out) | `partial` | `mask()`, `FieldCipher`, and pre-LLM `STOP`/abuse detection work across 4 scripts; post-generation no-promise filter and injection test suite land in Phase 4. |
| **G1** | 300-conversation eval harness & ₹/rescued shipment | `partial` | Token-to-INR cost model (`app/agent/cost.py`) is implemented; full 300-conversation harness script lands in Phase 6. |
| **G2** | Per-brand config (tone, allowed actions, languages) | `partial` | `brand_config` table and runtime enforcement in `evaluate_turn` / `build_opener_message` are live; Ops Console editor lands in Phase 5/6. |
| **B1** | Pincode serviceability check | `done` | `TMSClient.check_pincode` queries `GET /v1/pincodes/{pincode}` with a 5-min TTL cache and acts as a hard precondition inside `update_address`. |
| **B2** | Hindi & Tamil script replies | `done` | Devanagari and Tamil digit normalization, relative-day resolution, and native templates implemented in `templates.py` and `replies.py`. |
| **B3** | Outbound voice fallback | `not done` | Deferred until all mandatory items and live deployment are verified. |

---

## 5. Quickstart (Local Dev)

```bash
# 1. Create venv and install dependencies
make install

# 2. Configure local environment (never commit .env)
cp .env.example .env

# 3. Run Postgres locally (if Docker is installed) and apply migrations
docker compose up -d postgres
.venv/Scripts/alembic.exe upgrade head

# 4. Seed sample NDRs from the local pilot pack (optional)
.venv/Scripts/python.exe -m scripts.seed --pack data/pack/ndr_events.jsonl --limit 40

# 5. Run checks & server
make lint
make test
make secrets
make dev
```

### Environment Variables (`.env.example`)

| Variable | Purpose | Default / Example |
|---|---|---|
| `DATABASE_URL` | Async Postgres connection string | `postgresql+asyncpg://...` |
| `TMS_BASE_URL` | Dellivery TMS sandbox base URL | `https://d2fx6o52qv8n2b.cloudfront.net` |
| `TMS_API_KEY` | Default sandbox tenant key for poller/webhooks | *(local `.env` only)* |
| `TMS_TEST_API_KEY` | Separate key for live smoke tests | *(local `.env` only)* |
| `LLM_PROVIDER` | LLM provider selector | `gemini` |
| `LLM_API_KEY` | Gemini API key (empty falls back to deterministic parser) | *(local `.env` only)* |
| `LLM_MODEL` | Fast structured-output model | `gemini-2.0-flash` |
| `ENABLE_EVAL_HOOKS` | Enables `/api/eval/*` endpoints (`404` when `false`) | `false` (`true` on live eval) |
| `OPS_PASSWORD` | Optional admin password for chaos/shadow toggles | *(empty = open)* |
| `APP_ENCRYPTION_KEY` | Secret used by `FieldCipher` for stored phones/keys | *(local `.env` only)* |
| `SHADOW_MODE` | Queues TMS writes as `proposed` for ops approval | `false` |
| `CHAOS_ENABLED` | Enables fault-injection mode for demos | `false` |
| `REQUIRE_CONFIRMATION_IN_EVAL` | Skips confirmation round-trip on complete eval instructions | `false` |
| `POLL_INTERVAL_SECONDS` | Background poller cadence | `30` |
| `LOG_LEVEL` | Application log level | `INFO` |

---

## 6. Eval Hook Examples (`ENABLE_EVAL_HOOKS=true`)

Start a conversation for an AWB (reads from TMS sandbox using the supplied key):

```bash
curl -s -X POST http://localhost:8000/api/eval/conversations \
  -H "Content-Type: application/json" \
  -d '{"awb":"DLVSAMPLE100000","tms_api_key":"<TMS_SANDBOX_KEY>"}'  # pragma: allowlist secret
```

Deliver a customer turn synchronously (returns only after reasoning, pincode checks, and TMS write-back complete):

```bash
curl -s -X POST http://localhost:8000/api/eval/conversations/<CONVERSATION_ID>/messages \
  -H "Content-Type: application/json" \
  -d '{"text":"Main ghar pe nahi tha, parso subah theek hai"}'
```

---

## 7. AI Usage Log

- **Tools used:** Antigravity (Gemini) for pair-programming, module scaffolding, unit/integration test generation, and documentation drafting.
- **Verified & caught by hand against live TMS & pack data:**
  1. Probed the live TMS sandbox before Phase 2 and caught that `GET /v1/ndr` returns `{"data": [...]}` rather than `"items"`, and `GET /v1/shipments/{awb}` records uppercase events like `REATTEMPT_SCHEDULED`—updated `fake_tms.py` and reconciliation to match.
  2. Added `tzdata` to `pyproject.toml` after Windows `ZoneInfo("Asia/Kolkata")` failed during test collection.
  3. Fixed an NLU collision where `"Aaj match kaun jeeta?"` matched `"aaj"` as a same-day re-attempt instead of an off-topic `redirect`.
  4. Tightened `address_nlu.py` fallback splitting so non-address sentences (like `"Discount do toh kal shaam ko le lunga"`) never populate `line1`.

---

## 8. Known Limitations (Pilot Scope)

- Webhooks are verified only against the sandbox payload shape (`POST /api/webhooks/tms`); polling remains active as the primary source of truth.
- Customer chat currently runs as a web simulator + eval API rather than live Meta WhatsApp Business template dispatch.
- Regional Hinglish/Hindi/Tamil templates should undergo native-speaker copy review before general rollout.
- Rate-limit buckets and shipment locks run in-process for a single-worker pilot; horizontal scaling requires Redis/Postgres advisory locks and `SELECT ... FOR UPDATE SKIP LOCKED`.
