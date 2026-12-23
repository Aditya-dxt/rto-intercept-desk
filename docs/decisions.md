# Architectural Decisions Log

## 2026-12-21 — Python 3.11+ local compatibility with Python 3.12 container target
- **Context:** The local Windows environment runs Python 3.11.9, while production targets Python 3.12-slim.
- **Options:** Require Python 3.12 locally vs. target `>=3.11` in `pyproject.toml` and test on 3.11 locally + 3.12 in GitHub Actions CI.
- **Choice:** Support Python `>=3.11` without 3.12-only syntax (`type X = ...`), keeping Dockerfile and CI on 3.12.
- **Cost:** Minor syntax discipline; eliminates local toolchain mismatch.

## 2026-12-21 — Secret scanning via `detect-secrets` locally + `gitleaks` in CI
- **Context:** `gitleaks` binary is not installed on the Windows host, while CI runs on Ubuntu.
- **Options:** Skip local secret checks vs. run `detect-secrets` via `pip` in local pre-commit/Makefile and keep `gitleaks` in GitHub Actions CI.
- **Choice:** Both: `detect-secrets` locally and `gitleaks` in CI.
- **Cost:** Two tiny configs to maintain; guarantees zero secrets leak into git history.

## 2026-12-21 — Keep `docs/source/` and `data/pack/` out of git
- **Context:** The pilot pack (`2,000` NDRs, `300` conversations) and source handouts live locally during development.
- **Options:** Commit raw pack files vs. keep them in gitignored `data/pack/` and `docs/source/`.
- **Choice:** Gitignore both and distill requirements into `docs/discovery.md`.
- **Cost:** Evaluators cloning the repo must place their own pack in `data/pack/` to re-run the offline harness; keeps repo lean and clean.

## 2026-12-21 — Single in-process asyncio scheduler instead of Celery/Redis
- **Context:** We need background polling (`GET /v1/ndr`), 1-reminder timers, and `tms_outbox` startup sweeps.
- **Options:** Separate Celery/RQ worker + Redis broker vs. an in-process `asyncio` task loop inside FastAPI lifespan backed by Postgres `tms_outbox` and `poll_state`.
- **Choice:** In-process `asyncio` scheduler with Postgres-persisted state.
- **Cost:** Assumes single-instance deployment (`1` web worker) for the 2,000-event pilot; at 2,000-brand scale we would move polling/outbox workers to a separate queue consumer using `SELECT ... FOR UPDATE SKIP LOCKED`.

## 2026-12-22 — `aiosqlite` in dev tests only while targeting Postgres in production
- **Context:** Local Windows workstation lacks Docker/Postgres daemon, while production uses Neon/Railway Postgres with `JSONB`.
- **Options:** Require a running Postgres container for every `pytest` run vs. use `JSON().with_variant(JSONB, "postgresql")` and `sqlite+aiosqlite:///:memory:` in test fixtures while keeping `asyncpg` + Postgres migrations in production.
- **Choice:** `JSONB_VARIANT` with in-memory `aiosqlite` in `dev` test dependencies only.
- **Cost:** Dialect differences (e.g., Postgres-specific JSON operators) must be avoided or explicitly tested against live Postgres before deployment.

## 2026-12-23 — `REQUIRE_CONFIRMATION_IN_EVAL=false` policy for automated eval hooks
- **Context:** Automated tests may send a single complete instruction (e.g. `"kal subah, 400001 ke paas, flat 12..."`) expecting the TMS write immediately, while multi-turn dialogues may send a second `"Yes, correct"` turn.
- **Options:** Always require a `"confirming"` round-trip vs. execute immediately when all slots are complete and valid under `REQUIRE_CONFIRMATION_IN_EVAL=false`, and acknowledge follow-up confirmations in terminal `done` without re-writing.
- **Choice:** Configurable via `REQUIRE_CONFIRMATION_IN_EVAL` (default `false` for eval hooks, `true` optional for interactive chat).
- **Cost:** If an eval customer changes their mind on turn 2 after already giving a complete instruction on turn 1, a superseding action would be needed; documented and controlled via one flag.
