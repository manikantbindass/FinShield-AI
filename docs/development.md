# Development

Use Python 3.12, Node.js 22, and the lockfiles. All scripts run from the repository root unless specified.

## Fast loop with SQLite

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -c requirements.lock -e '.[dev,ml]'
alembic upgrade head
export DEMO_MODE=true
read -rs DEMO_ADMIN_PASSWORD
export DEMO_ADMIN_PASSWORD
python -m scripts.seed_demo
unset DEMO_ADMIN_PASSWORD
uvicorn apps.api.main:app --no-access-log
```

On Windows activate with `.venv\Scripts\Activate.ps1` and set environment variables for the shell with `$env:VARIABLE = ...`. The development datastore is `finshield.db`. The seed runs once and preserves the original password on reruns. If using the Compose `.env`, leave its credentials out of log output.

In a second terminal, start the web app.

```bash
cd apps/web
npm ci
npm run dev
```

SQLite mode uses a relational graph projection, in-process rate limiting, and in-process cosine search. The Docker profile verifies PostgreSQL/pgvector, Redis and Neo4j. The API schema is available through `/docs` on port 8000 while running the local development API directly.

## Checks

```bash
python -m ruff check .
python -m ruff format --check .
python -m pytest --cov=apps.api --cov=services --cov-report=term-missing
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```

The web type-check command generates Next.js route types and checks them with the native TypeScript 7 compiler. Next.js and the ESLint TypeScript parser also use the TypeScript 6 JavaScript compiler API during builds and linting.

With a seeded web server running, export the local demo password and run `npx playwright test` from `apps/web`. Install Chromium once with `npx playwright install chromium`, or set `PLAYWRIGHT_CHANNEL=chrome` to use installed Chrome. Screenshot capture also requires `FINSHIELD_SCREENSHOT_DIR` to point to `docs/assets`. The browser suite uses a fresh browser context for each test.

Use `pre-commit install` after installing Python and frontend development dependencies. Regenerate Python package pins with a fresh Python 3.12 environment after changing dependency ranges, retain the API/ML runtime dependency closure, and verify an image build on Linux. Run `npm install` inside `apps/web` to update the npm lockfile.

## Synthetic data

```bash
python -m scripts.generate_data --customers 10000 --transactions 100000 --fraud-rate 0.02 --seed 417
python -m ml.pipelines.train --observations 6500
```

See [generator methodology](../ml/datasets/README.md) and [model governance](model-governance.md).
