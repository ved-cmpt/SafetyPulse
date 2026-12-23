# QA and test report

All results below come from real runs on the development machine (Windows 11, Docker Desktop
29.6, PostgreSQL 17 in Docker, Python 3.12.10, Node 24.18) on 2026-12-22. Nothing is mocked at
the API ↔ database boundary.

## Backend

| Check | Command | Result |
|---|---|---|
| Lint | `uv run ruff check app tests alembic` | pass |
| Format | `uv run ruff format --check app tests alembic` | pass (71 files) |
| Types | `uv run mypy app` | pass (57 files, 0 issues) |
| Migrations | `alembic upgrade head` → `downgrade base` → `upgrade head`, `alembic check` | pass, no model/migration drift |
| Deterministic seed | `FIXED_NOW=2026-12-15T18:00:00Z uv run python -m app.seed --check` | pass, identical counts on repeat |
| Integration tests | `uv run pytest --cov=app` | **87 passed**, 89 % line coverage (see final run below) |
| Dependency audit | `uvx pip-audit --strict` on the exported locked runtime set | no known vulnerabilities |

The suite rebuilds `safetypulse_test` from an empty schema through the real migrations and freezes
the clock at 2026-12-15 18:00 UTC. Every test drives the public HTTP API through its own seeded
demo workspace (real cookies, CSRF and transactions).

### Coverage of the required test areas

| Requirement (§10) | Tests |
|---|---|
| Role and department scope | `test_isolation_scope.py`: out-of-scope 404s, viewer read-only and no drafts, reviewer scoping, admin-only endpoints, manager-only audit search, scoped dashboard/export filters |
| Workspace isolation for every core resource and export | `test_workspaces_are_isolated_for_every_core_resource` (10 collections + audit), cross-workspace mutation and references rejected, export/search/notification isolation, persona switch cannot target another workspace |
| Program activation and archive gates | activation field gates, PO cannot activate, manager cannot activate own program, archive reason, `archive_blocked`, transfer, archived read-only |
| Obligation recurrence (month-end, leap year) | `test_add_months_clamped` (8 cases), monthly Jan 31 → Feb 28 → Mar 31 → Apr 30 via the scheduler, annual Feb 29 2028 → 2029–2031 Feb 28 → Feb 29 2032 |
| Overdue, timezone, waived exclusion | local-midnight boundary from the tz database (UTC date ≠ local date), waived occurrence leaves the acceptance-rate denominator |
| Evidence acceptance/return with independent reviewer | owner cannot accept, non-assigned coordinator cannot accept, return needs reason, resubmission, terminal state |
| Immutable published documents, diff, stale approval, one effective version, concurrent publication | DB trigger blocks UPDATE/DELETE, partial unique index blocks a second effective revision, line diff, stale content hash → 409, two threads publish → exactly one 200 + one 409 |
| Reviewer assignment and independent approvals | author cannot review, final approver blocked until required reviewers approve, consulted can comment but not decide, unassigned user cannot decide |
| Finalized minutes amendment history | author cannot review own minutes, finalize requires review, DB trigger on finalized minutes, amendment requires reason, v1 superseded / v2 finalized |
| Linked actions and verification independence | decision → action, assignee cannot verify, named verifier only, reject needs reason, due-date change needs reason, manager-only cancel with reason |
| Change approval and blocked closure | impact fields required before review, final approver independence, frozen version trigger, closure blockers (effectiveness, unverified action, unpublished document), documented exception, seeded CHG-005 blocked |
| Improvement unit consistency | unit mismatch, non-comparable window, overlap with baseline, measurement required before effectiveness review, completion blocked by open required action |
| Notification and recurrence dedupe | reminders twice → 0 new, recurrence twice → 0 new, job failure recorded while other jobs continue, advisory lock prevents overlapping runs |
| Session reset and expiry | inactivity expiry, sliding renewal up to the absolute limit, logout, reset replaces only own workspace (audited), confirmation required, session-creation rate limit, record quota |
| Audit records | before/after snapshots on transitions, publication, export and reset events, manager audit search |
| Formula injection, XLSX reopen/headers/filters/count reconciliation | `test_exports_reporting.py`: reopen with openpyxl, sheet order, frozen panes, autofilters, no formula cells, quote-prefixed dangerous text, Overview KPIs equal dashboard values, row counts equal API/DB counts, scoped and filtered exports, empty-period notes and N/A, CSV neutralization, export rate limit and audit |
| Pagination and validation | page size bounds, disjoint pages with stable totals, consistent 422 error shape with field errors, length limits, JSON 404 for unknown routes |
| Production configuration | placeholder or short secrets, http URL, insecure cookies, local DB password and `FIXED_NOW` are all rejected |

### Defects found by the suite and fixed

1. `GET /reviews/{id}` and `/changes/{id}` returned 500: the change version serializer validated ORM
   link rows as nested models.
2. Write responses showed stale relationship values (for example `verified_by: null` right after a
   verification). Detail serializers now flush and refresh the record.
3. Event timelines ordered ties by random UUID. Added identity `seq` columns (migration `0002`).
4. `created_at` used the database clock while business rules used the application clock. Both now
   use the application clock.
5. Notification and occurrence "created" counts used an unreliable `rowcount` for
   `INSERT … ON CONFLICT DO NOTHING` (it reported −1). They now count via `RETURNING`.
6. Impact assessment could not be completed: edits were draft-only while new versions were refused.
   HSE coordination can now edit the unfrozen version during assessment.
7. 500 responses had no `request_id`. Error handlers now read it from the request state.

### Measured performance (local, warm, seeded workspace)

| Operation | Budget (§9) | Measured |
|---|---|---|
| Dashboard (`GET /dashboard`) | < 1 s | about 100 ms |
| Action list, 25 rows | < 1 s | about 110 ms |
| Management workbook | < 5 s | about 420 ms (22 KB) |
| New demo session (seeds a workspace) | n/a | about 1.2 s warm in-process, about 5 s on a cold first request |

Measured with the test client by `test_performance_budget` (printed `PERF` line) and by a local
uvicorn smoke run. These are local-machine numbers, not an SLA.

## Frontend

| Check | Command | Result |
|---|---|---|
| Lint | `npm run lint` (ESLint 10, typescript-eslint, react-hooks) | 0 problems |
| Types | `npm run typecheck` | pass |
| Unit tests | `npm test` (Vitest + Testing Library, jsdom) | **41 passed** in 10 files |
| Production build | `npm run build` | pass; pages lazy-loaded, the charts chunk is about 131 kB gzipped |
| Dependency audit | `npm audit --omit=dev --audit-level=high` | 0 vulnerabilities |

Unit tests cover the API client (CSRF header, error parsing, version conflicts, network errors),
capability-gated controls, status badges, Markdown sanitization (script, event handlers,
`javascript:` links, iframes), line diff and the diff view, server field errors mapped onto form
inputs, dashboard N/A rendering, date and timezone formatting, pagination and filter query strings,
and the measurement comparability checks.

## Browser journeys (Playwright, Chromium)

Run against the **production Docker image** (`docker compose up --build`, http://localhost:8010)
with the real API and PostgreSQL. No network mocks:
`E2E_BASE_URL=http://localhost:8010 npx playwright test` → **13 passed** (1.3 min, retries
disabled). The same suite also passed against the Vite dev server and `vite preview`.

| Spec | What it proves |
|---|---|
| journey 1 | owner submits evidence for `OBL-016`; the owner has no accept control; the coordinator accepts; the dashboard *Outstanding obligations* KPI drops by one |
| journey 2 | `PRC-003` revision → reviewer requests changes → edit and resubmit (round 2) → reviewer and manager approve → coordinator publishes → previous version superseded |
| journey 3 | committee decision creates an action → assignee submits → independent verification; minutes reviewed and finalized |
| journey 4 | change request through impact assessment, review, implementation, effectiveness and closure |
| workbook / reports | `.xlsx` download is a valid workbook; CSV report download. Workbook contents, filters and reconciliation are verified in the backend suite |
| permissions | viewer has no create/approve/export controls; reviewer and owner see only their commands; API returns 403; admin-only console |
| session | two visitors get isolated workspaces; CSRF-less write rejected |
| mobile / keyboard | navigation drawer at 390 px; skip link, focus order, Escape closes dialogs |
| smoke | every main page, form and seeded record renders without console errors |

Defects found and fixed during e2e runs: starting a demo left the session-gate screen visible because
of a query-cache reset; the search page misread the `{q, results}` response; the admin form used a
wrong role value.

Screenshots from the running Docker stack are in [docs/screenshots](screenshots/). Regenerate them
with `npx playwright test --config e2e/screenshots.config.ts`.

## Docker

| Check | Result |
|---|---|
| `docker compose up --build -d` | builds the multi-stage image (node 24 → uv-locked Python 3.12 → slim runtime); `migrate` exits 0 and the schema is at `0002`; `api` healthy; `worker` running |
| `GET /api/v1/health/ready` | `{"status":"ok","schema_version":"0002","last_scheduler_run":…}` (the worker had already run) |
| SPA fallback | `GET /app/dashboard` → 200 `text/html` |
| Non-root | `docker compose exec api id` → `uid=10001(app)` |
| Worker | runs `python -m app.jobs loop`; each pass is recorded in `scheduled_runs` |

## CI

`.github/workflows/ci.yml` defines the backend, frontend, e2e, docker and dependency-audit jobs. Each
command in it was run locally with the results above. The workflow itself has **not run on GitHub
yet**, because the repository has not been pushed.

## Known limitations

* Not deployed: public hosting requires the owner's approval, accounts and secrets.
* Evidence is synthetic text, not file uploads. Notifications are in-app only.
* The audit log is application-level history, not tamper-proof or certified.
* A new demo session takes about 1–2 s because it seeds a full workspace.
* Browser tests ran in Chromium only (not Firefox or WebKit). Create forms for improvements,
  committees, meetings and admin users are covered by the render smoke test and the backend API
  tests, not by a full browser create flow.
* The persona selector truncates long role labels at narrow widths.
* No testing with an actual screen reader. Accessibility rests on semantic markup, labels, keyboard
  tests and visible focus.

## Hosted configuration (2026-12-22)

The production image was run as one container with a 512 MB limit behind an HTTPS proxy, with an empty
PostgreSQL database that required TLS, and with the settings in `render.yaml`.

| Check | Result |
|---|---|
| Browser journeys against that container | 13 passed |
| Backend integration tests | 102 passed |
| Frontend unit tests | 41 passed |
| Peak memory during the browser journeys | 175 MB, no out-of-memory kills |
| Start with the database not ready yet | waited, migrated, then served |
| Restart with 15 existing workspaces | data kept; reminders and recurrence caught up for all 15 |

Response times with the CPU limited to 0.1, the size of a free instance (single measurements):

| Step | Time |
|---|---|
| Container start to first answer | 29 s |
| Try the demo (creates and seeds a workspace) | 13.8 s |
| Dashboard | 2.5 s |
| Excel workbook | 4.6 s |

This was a local simulation. Render and Neon themselves have not been tested yet.
