# SafetyPulse

**Corporate HSE program and compliance management, demonstrated with fictional data.**

**Live demo:** [safetypulse-bk82.onrender.com](https://safetypulse-bk82.onrender.com). The free host sleeps when idle, so the first visit
can take about a minute to wake up.

SafetyPulse brings HSE programs, internal obligations and evidence, controlled procedures, stakeholder
reviews, safety committees, actions, change management, improvement initiatives, dashboards and an
Excel management workbook into one role-aware workspace. Every visitor gets a private, freshly seeded
demo workspace, so they can approve, publish and close records without affecting anyone else.

Independent portfolio simulation | Fictional records.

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
| Case study | one finding followed from an incomplete note to a verified action, a procedure revision and a follow-up measure |
| Review queue | overdue, returned, reopened and incomplete records in one list |
| Reporting | dashboard KPIs with definitions, numerators and N/A rules; five reports (CSV); filtered `.xlsx` workbook with recount formulas |
| Documents | program proposal and committee packet (Word, PDF), briefing (PowerPoint, PDF), blank templates |
| Platform | notifications inbox, audit timeline per record, scoped search, persona switcher, admin console, scheduler |

## 60-second walkthrough

1. Open the app and choose **Open case study**. A walkthrough finding says "resolved" but has no evidence, verifier or date.
2. Read the timeline. Each stage shows the decision, the evidence, who reviewed it and what blocks the next step.
3. Choose **Continue as Sam Okafor**. Resubmit `ACT-001` with an evidence reference, then switch to Taylor Quinn to verify it.
   Sam cannot verify the work, because the verifier must be someone else.
4. Compare procedure `PROC-001` revision 1.0 with 3.0, and see which reviewer comment led to which change.
5. Open **See a completed case**. Completeness of reviewed records went from 5 of 8 to 7 of 8 (fictional figures, below the
   illustrative 90% target).
6. Download the proposal, committee packet, slides or workbook. They are built from the records on screen.

The longer script is in [docs/demo-script.md](docs/demo-script.md).

## Example documents

[`portfolio/SafetyPulse/`](portfolio/SafetyPulse/) holds files produced by the app: a proposal and committee packet in Word
and PDF, four slides in PowerPoint and PDF, the Excel workbook and blank templates. The top folder follows the open case;
`completed-case/` follows the finished one.

## Sample records

| | Open case | Completed case |
|---|---|---|
| Source note (reference only) | `OBS-001` | `OBS-101` |
| Committee meeting | `MTG-001` | `MTG-101` |
| Action from the decision | `ACT-001` | `ACT-101` |
| Change proposal | `CHG-001` | `CHG-101` |
| Procedure | `PROC-001` | `PROC-101` |
| Improvement measure | `IMP-001` | `IMP-101` |

Switch person at the bottom left of the app. Casey Brooks (coordinator) can open every document; Sam Okafor owns the work;
Taylor Quinn verifies it; Morgan Hale approves; Robin Marsh reviews; Parker Lee can only read published content.

## Screenshots

Captured from the running app with fictional data. The workbook page was rendered with LibreOffice.

| Case study | Revision comparison |
|---|---|
| ![Case study with next steps](docs/screenshots/11-case-study.png) | ![Procedure revisions compared line by line](docs/screenshots/12-revision-comparison.png) |
| **Committee action** | **Workbook quality checks** |
| ![Action with a returned and a verified attempt](docs/screenshots/13-committee-action.png) | ![Workbook sheet that recounts the server figures](docs/screenshots/14-workbook-quality-checks.png) |
| **Dashboard** | **Landing page** |
| ![Dashboard](docs/screenshots/02-dashboard.png) | ![Landing page](docs/screenshots/01-landing.png) |

More in [docs/screenshots](docs/screenshots/).

## Quick start (Docker)

Requirements: Docker with Compose v2. Host ports used: **8010** (app) and **5433** (PostgreSQL). Both
bind to 127.0.0.1 only.

```bash
docker compose up --build -d          # db → migrate (one-off) → api + worker
open http://localhost:8010            # then choose "Try the demo"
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
* [Demo script](docs/demo-script.md): the case study and five guided journeys, persona by persona
* [Deployment](docs/deployment.md)
* [QA and test report](docs/qa.md)
* [Product specification](docs/PROJECT_SPEC.md)
* API reference: `http://localhost:8010/api/v1/docs` (OpenAPI)

## Repository layout

```
backend/    FastAPI app (app/), Alembic migrations, pytest suite
frontend/   React + TypeScript SPA, Vitest unit tests, Playwright e2e (frontend/e2e)
infra/      database init script (creates the test database)
render.yaml hosting blueprint
portfolio/  example documents produced by the app
tools/      LibreOffice container used only to check the generated files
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
* Every record that goes into a generated file is checked against the persona's access. Viewers cannot export drafts.
* Workbook and CSV exports neutralize formula-like text. Markdown is sanitized before rendering. CSP
  blocks inline scripts.
* No secrets in the repository: `.env` is git-ignored and `.env.example` holds placeholders only.

## Deployment

The [live demo](https://safetypulse-bk82.onrender.com) runs on Render and Neon.
`render.yaml` describes a single free Render web service that uses a free Neon PostgreSQL database.
The container migrates the database before it starts serving and runs the scheduled jobs itself.
Step-by-step instructions are in [docs/deployment.md](docs/deployment.md).

With Docker Compose the migration step and the scheduler run as separate containers instead.

## License

[MIT](LICENSE)
