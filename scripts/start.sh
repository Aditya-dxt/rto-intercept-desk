#!/usr/bin/env sh
set -eu

echo "Running Alembic migrations..."
alembic upgrade head

if [ "${SEED_ON_EMPTY:-true}" = "true" ] && [ -f "data/pack/ndr_events.jsonl" ]; then
  python -m scripts.seed --pack data/pack/ndr_events.jsonl --limit 40 || true
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
