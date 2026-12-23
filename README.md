# SafetyPulse

**Corporate HSE program and compliance management, demonstrated with fictional data.**

Live demo: coming soon.

SafetyPulse brings HSE programs, internal obligations and evidence, controlled procedures, stakeholder
reviews, safety committees, actions, change management, improvement initiatives, dashboards and an
Excel management workbook into one role-aware workspace. Every visitor gets a private, freshly seeded
demo workspace, so they can approve, publish and close records without affecting anyone else.

> **Disclaimer.** All organizations, people, programs, documents and figures are fictional.
> SafetyPulse demonstrates workflow software. It does not provide legal or regulatory advice and does
> not assess compliance. It holds no certification, and its audit history is application-level (not
> tamper-proof). It is not affiliated with any employer.

## What it demonstrates

| Module | Highlights |
|---|---|
| Programs | register, objectives, activation gate (manager, not the owner), periodic reviews with history, archive with transfer of open work |
| Obligations | one-time, monthly, quarterly, annual and custom recurrence with month-end and leap-day handling, evidence submission, independent acceptance or return, waivers with reasons |
| Documents | Markdown revisions, immutable published versions, one effective version, line diff, print view, review-due reminders |
| Reviews | required and consulted reviewers plus final approver, hash-bound decisions (stale approvals rejected), request changes, resubmission rounds |
| Committees | members, meetings, agenda, attendance, minutes draft → review → finalize, reasoned amendments, decisions that create actions |
| Actions | one register for all sources, assignee and independent verifier, due-date changes need a reason, event timeline |
| Changes | versioned proposals, impact assessment, stakeholder review, implementation actions, linked document revisions, effectiveness review, closure checklist |
| Improvements | baseline, target, unit- and window-consistent measured results, linked actions |
| Reporting | dashboard KPIs with definitions, numerators and N/A rules; five reports (CSV); filtered `.xlsx` workbook |
| Platform | notifications inbox, audit timeline per record, scoped search, persona switcher, admin console, scheduler |

## Screenshots

Captured from the running Docker stack (fictional data):

| Dashboard | Change closure checklist |
|---|---|
| ![Dashboard](docs/screenshots/02-dashboard.png) | ![Change request](docs/screenshots/07-change-closure.png) |
| **Landing page** | **Mobile** |
| ![Landing](docs/screenshots/01-landing.png) | ![Mobile dashboard](docs/screenshots/10-mobile-dashboard.png) |

More in [docs/screenshots](docs/screenshots/).

## Quick start (Docker)

Requirements: Docker with Compose v2. Host ports used: **8080** (app) and **5433** (PostgreSQL). Both
bind to 127.0.0.1 only.

```bash
docker compose up --build -d          # db → migrate (one-off) → api + worker
open http://localhost:8080            # then choose "Try the demo"
```

Useful commands:

```bash
docker compose run --rm migrate                       # apply migrations (alembic upgrade head)
docker compose run --rm api python -m app.seed        # optional: a persistent local sample workspace
docker compose run --rm api python -m app.jobs once   # run recurrence, reminders and cleanup once
docker compose logs -f api worker
docker compose down                                   # add -v to drop the database volume
```

Copy `.env.example` to `.env` to override settings. Defaults are for local use only. In production
the app refuses to start with placeholder secrets, http URLs, insecure cookies or a fixed clock.

## Local development

Backend (Python 3.12, [uv](https://docs.astral.sh/uv/)):

```bash
docker compose up -d db                       # PostgreSQL on 127.0.0.1:5433 (also creates safetypulse_test)
cd backend
uv sync --frozen
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
```

Frontend (Node 24):

```bash
cd frontend
npm ci
npm run dev                                   # http://localhost:5173, proxies /api to the backend
```

## Tests and checks

```bash
# backend: lint, types, PostgreSQL integration tests (uses the separate safetypulse_test database)
cd backend
uv run ruff check app tests alembic && uv run ruff format --check app tests alembic
uv run mypy app
uv run pytest --cov=app

# frontend
cd frontend
npm run lint && npm run typecheck && npm test && npm run build

# browser journeys (API + built SPA running, see docs/qa.md)
npx playwright test
```

CI (`.github/workflows/ci.yml`) runs all of the above. It also migrates an empty database, checks
model/migration drift, runs a deterministic seed, builds the Docker image and audits dependencies.

Latest results and measured performance: [docs/qa.md](docs/qa.md).

## Documentation

* [Architecture](docs/architecture.md): components, tenancy, authorization, integrity, time, metrics, scheduler
* [Design decisions](docs/decisions.md)
* [Demo script](docs/demo-script.md): the five guided journeys, persona by persona
* [Deployment](docs/deployment.md)
* [QA and test report](docs/qa.md)
* [Product specification](docs/PROJECT_SPEC.md)
* API reference: `http://localhost:8080/api/v1/docs` (OpenAPI)

## Repository layout

```
backend/    FastAPI app (app/), Alembic migrations, pytest suite
frontend/   React + TypeScript SPA, Vitest unit tests, Playwright e2e (frontend/e2e)
infra/      database init script (creates the test database)
render.yaml hosting blueprint
docs/       architecture, decisions, QA, demo script, specification
compose.yaml, Dockerfile, .env.example, .github/workflows/ci.yml
```

## Security notes

* Opaque session cookie (HttpOnly, SameSite=Lax, Secure in production); only a hash is stored. HMAC
  CSRF token on every write. There is no CORS: the SPA and API share one origin.
* Default-deny capabilities, department scoping and workspace isolation are enforced in SQL. Composite
  foreign keys stop cross-workspace references in the database itself. Hidden records return 404.
* Independent approval, verification and evidence review are enforced on the server. The UI only hides
  controls.
* Database triggers keep published revisions, frozen change versions and finalized minutes immutable.
* Rate limits and quotas: sessions per IP, writes, exports and records per workspace.
* Workbook and CSV exports neutralize formula-like text. Markdown is sanitized before rendering. CSP
  blocks inline scripts.
* No secrets in the repository: `.env` is git-ignored and `.env.example` holds placeholders only.

## Deployment

`render.yaml` describes a single free Render web service that uses a free Neon PostgreSQL database.
The container migrates the database before it starts serving and runs the scheduled jobs itself.
Step-by-step instructions are in [docs/deployment.md](docs/deployment.md).

With Docker Compose the migration step and the scheduler run as separate containers instead.

## License

[MIT](LICENSE)
