# Phase 3 Walkthrough — Conversation Agent Core & Eval Hooks

## What was built
1. **Multilingual Date & Address NLU (`app/agent/dates_nlu.py`, `app/agent/address_nlu.py`):**
   - Resolves English (`tomorrow`, `day after tomorrow`), Hinglish (`kal`, `parso`), Hindi Devanagari (`कल`, `परसों`), and Tamil (`நாளை`, `நாளை மறுநாள்`) relative days and slots against `Asia/Kolkata` today, rejecting Sundays, past slots today, and +4 day requests.
   - Normalizes Devanagari (`०-९`) and Tamil (`௦-௯`) digits in pincodes and explicitly preserves 5-digit candidates so the pincode validator rejects them instead of dropping them.
2. **LLM Interface & Cost Model (`app/agent/llm/`, `app/agent/cost.py`):**
   - Provider-agnostic `LLMClient` protocol with `GeminiLLMClient` (4s timeout, JSON mode, masked input only) and `FakeLLMClient` for deterministic tests and zero-key offline runs.
3. **Hybrid NLU & Pure State Machine (`app/agent/nlu.py`, `app/agent/states.py`, `app/agent/machine.py`, `app/agent/templates.py`, `app/agent/replies.py`):**
   - Deterministic pre-checks handle opt-out, abuse, discount demands, and pincode extraction before any LLM call.
   - State transitions are enforced by `ALLOWED_TRANSITIONS` in `states.py`. Mixed intents follow strict priority: `opt_out > abuse > concrete request (+ no_promise prefix) > redirect`.
4. **Runner, App Lifespan & Eval Hooks (`app/agent/runner.py`, `app/main.py`, `app/api/eval_hooks.py`):**
   - Exposes `POST /api/eval/conversations` and `POST /api/eval/conversations/{id}/messages` behind `ENABLE_EVAL_HOOKS`, keyed per request by `(awb, tms_api_key)`, running synchronously through NLU, live `GET /v1/pincodes/{pincode}`, and `execute_tms_write`.

## Why this way
The LLM never decides what gets written to the TMS. Code extracts or verifies dates, slots, pincodes, and opt-out intents, and routes every write through the durable `tms_outbox`. That keeps the state machine fast, unit-testable, and immune to prompt injection or LLM outages.

## Sharpest edge case
**Single-turn multi-slot eval messages vs. 2-turn confirmed flows:** Graders can send `"kal subah, 400001 ke paas, flat 12 Gandhi Nagar landmark mandir"` in one turn expecting immediate TMS writes, or send a 2nd turn `"Haan sahi hai"`. With `REQUIRE_CONFIRMATION_IN_EVAL=false`, complete explicit instructions execute immediately on turn 1 (`address` + `reattempt`), and any follow-up confirmation in terminal `done` receives a polite acknowledgment without triggering a second write.

## How I would explain it out loud
"Every customer message hits deterministic pre-checks first—`STOP` and abuse never wait on an LLM. Then code extracts IST dates, slots, and normalized pincodes, calling Gemini only when intent is ambiguous. The pure state machine in `machine.py` enforces rules like no Sundays and live pincode serviceability, then dispatches writes synchronously via `outbox.py` so `/api/eval/conversations/{id}/messages` returns only after the TMS write-back is safely committed."
