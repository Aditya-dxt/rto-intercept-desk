# Contributing

1. Create a Python virtual environment and install dev dependencies:
   ```bash
   make install
   ```
2. Install frontend dependencies if modifying the console:
   ```bash
   cd console && npm ci
   ```
3. Before opening a PR or committing, verify all checks pass:
   ```bash
   make lint
   make test
   make secrets
   cd console && npm run typecheck && npm run build
   ```
4. Never commit `.env`, API keys, or `data/pack/` datasets.
