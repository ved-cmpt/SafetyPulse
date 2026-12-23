# SafetyPulse architecture

SafetyPulse is a modular monolith: one React single-page app and one FastAPI service that share an
origin, backed by PostgreSQL, with one scheduler worker. All data is fictional.

```
Browser ── HTTPS ──► FastAPI container (same origin)
                      ├─ /            React SPA (static files + client-side route fallback)
                      ├─ /api/v1/...  JSON API (OpenAPI at /api/v1/docs)
                      └─ exports: openpyxl (.xlsx), python-docx, python-pptx, reportlab (.pdf)
                              │
                              ▼
                         PostgreSQL 17  ◄── worker (python -m app.jobs loop):
                                             recurrence, reminders, demo cleanup
```

In production one image runs three roles: `migrate` (one-off `alembic upgrade head`), `api` (uvicorn)
and `worker` (scheduler). FastAPI serves the built SPA itself. That is the "equivalent same-origin
gateway" the requirements allow, so cookies, CSRF and CORS stay simple: no CORS is enabled at all.

## Backend layout (`backend/app`)

| Package | Responsibility |
|---|---|
| `core/` | settings (and production safety checks), clock (single time source), errors, JSON logging with request IDs, session/CSRF primitives |
| `db/` | declarative base, `WorkspaceOwned` mixin, `ws_args()` composite same-workspace foreign keys, engine/session |
| `models/` | 44 tables: identity, programs/obligations, documents/reviews, committees, actions/changes/improvements, notifications/audit/scheduler |
| `services/` | All business rules: `access` (capabilities and visibility), one module per domain workflow, `records` (codes, audit, notifications, rate limits), `metrics` (one KPI implementation), `jobs`, `demo` |
| `api/` | Thin routers: parse, call a service, serialize. `deps.get_ctx` authenticates the session, checks CSRF, rate-limits writes and owns the transaction |
| `exports/` | Workbook builder, plus document content models and their Word, PDF and PowerPoint renderers |
| `seed/` | Deterministic fictional dataset, created per visitor |
| `jobs/` | Scheduler entry point (`once` / `loop`) |

Routers never change state directly. Every state change goes through a service function that:

1. loads the record with `SELECT … FOR UPDATE` when it changes workflow state,
2. checks `expected_version` (optimistic concurrency → `409 version_conflict`),
3. checks capability, department scope and independence (`self_approval_forbidden`),
4. applies the transition and bumps `version`,
5. writes an audit event (before/after snapshot) and notifications in the **same transaction**.

`get_ctx` commits after the endpoint returns (FastAPI `Depends(scope="function")`), so the response is
sent only after the state change and its audit trail are durable. Any error rolls both back.

## Multi-tenancy: per-visitor demo workspaces

* `POST /api/v1/demo/sessions` creates a **workspace** and seeds it in about 1.2 s. It sets an opaque random
  token cookie (`sp_session`, HttpOnly, SameSite=Lax, Secure in production; only its SHA-256 is
  stored) and a readable `sp_csrf` cookie. The CSRF value is an HMAC of the token and must be echoed in
  `X-CSRF-Token` on every unsafe request.
* Every workspace table has `workspace_id` and `UNIQUE(workspace_id, id)`. Every foreign key between
  workspace tables is **composite** `(workspace_id, x_id) → (workspace_id, id)`. The database itself
  refuses cross-workspace references, even if a bug skipped an application check.
* Sessions expire after 120 minutes of inactivity or 24 hours absolute. The scheduler deletes expired
  workspaces (cascade). A confirmed reset replaces only the caller's workspace.
* Limits: 100 added records per workspace, 600 writes/hour, 40 exports/hour, 30 new
  sessions/hour per client IP, 200 active workspaces. The rate events are stored in PostgreSQL so they work across processes.

## Authorization

`services/access.py` defines default-deny **capabilities** per role (exposed to the UI through `/me`).
It also defines **visibility rules** as SQL `WHERE` clauses per model and persona. Lists, detail lookups,
search, reports, audit timelines and the workbook use the same clauses, so they cannot drift apart. A
record outside your scope returns `404`, which does not reveal that it exists.

| Role | Scope highlights |
|---|---|
| HSE Manager | all workflows in assigned departments; activation, final approval, waivers, closure |
| HSE Coordinator | manages schedules, evidence review, publication, verification; no self-approval |
| Program Owner | owns programs, drafts revisions, submits evidence and changes; cannot approve own work |
| Stakeholder Reviewer | decides on assigned review rounds; comments |
| Read-only Viewer | published documents, active programs, aggregate dashboard |
| Demo Administrator | fictional users/departments, run jobs now, scheduler history |

Independence rules: approvers, evidence reviewers and action verifiers are never the author, owner,
submitter or assignee of the same record.

## Data integrity in PostgreSQL

* Enums are `VARCHAR` with `CHECK` constraints (portable, migration-friendly).
* Partial unique indexes guarantee one **effective** revision per document, one **open** revision per
  document, one draft minutes revision per meeting, and notification dedupe keys.
* Triggers make published document revisions content-immutable. They also block deletes except during
  expiry purge (`SET LOCAL safetypulse.allow_purge`), freeze change-request versions once reviewed,
  and make finalized minutes read-only.
* Review decisions record the SHA-256 of the content that was reviewed. A decision against a stale hash
  is rejected (`409 stale_version`), and publication requires an approved round for the exact content.
* Reference codes (`PRG-001`, `ACT-014`, …) come from a per-workspace counter row updated atomically.
* `audit_events.seq` / `action_events.seq` (identity) give a total order when timestamps tie.

## Time

`core/clock.py` is the only time source, including ORM `created_at`/`updated_at` defaults. Instants
are stored in UTC. Business dates such as due and effective dates are local dates in the workspace
timezone (America/Edmonton by default; tz database rules apply). "Overdue" means the due date is
before *today in the workspace timezone*. Reporting periods have an inclusive start date and an
exclusive next-day end in local time. Monthly recurrence is computed from the anchor date
(`add_months_clamped(anchor, k × interval)`), so Jan 31 → Feb 28/29 → Mar 31 never drifts.
Tests freeze the clock.

## Metrics and exports

`services/metrics.py` computes every KPI once (value, numerator, denominator, definition, period vs.
as-of semantics). The dashboard, reports and the workbook's Overview sheet all call it. Rates with a
zero denominator are `N/A`, not 0 %. The workbook:

* uses the caller's visibility rules and the dashboard filters (department, program, owner, period),
* writes server figures as values. Formulas appear only on `Case Summary` and `Quality Checks`, beside the value they
  check. Text cells are forced to string type and quote-prefixed when they
  begin with `= + - @` or control characters, and CSV reports prefix `'` for the same reason,
* uses typed date/number cells, frozen header rows, named Excel tables with filters, and column widths. It shows a no-data
  note on empty sheets and refuses a selection above 5,000 rows per sheet,
* is built in memory (bounded by the row cap) and streamed with `Cache-Control: no-store`. Each export
  is audited and rate-limited.

### Cases and submissions

An improvement case links records that already exist: a source note kept as an external reference, a meeting, an action, a
change, a procedure and an improvement. It holds no workflow state of its own. The timeline, the next steps and the blocked
reasons are read from the linked records each time.

Each completion attempt is a row in `action_submissions` with its evidence reference, submitter, reviewer, decision and date.
*Documentation completeness* divides reviewed submissions that hold an evidence reference, a reviewer and a review date by
all submissions reviewed in the period. Pending attempts and canceled actions are left out, and each attempt counts once. It
is separate from the action verification rate.

### Documents

`exports/content.py` builds one content model for each document from saved records. `docx.py`, `pdf.py` and `pptx.py` render
that model, so the formats cannot disagree. The API image has no office suite.

| Route (under `/api/v1`) | Parameters |
|---|---|
| `GET /exports/management-workbook` | `department_id`, `program_id`, `owner_id`, `from`, `to` |
| `GET /programs/{id}/proposal` | `format=docx\|pdf` |
| `GET /meetings/{id}/packet` | `format=docx\|pdf`, `revision` (minutes) |
| `GET /changes/{id}/briefing` | `format=pptx\|pdf`, `revision` (proposal version) |
| `GET /templates/{meeting-minutes\|inspection-record}` | `format=docx\|pdf` |
| `GET /cases`, `/cases/{id}`, `/programs/{id}/case-summary` | JSON |
| `GET /review-queue` | `flag`, `department_id`, `program_id`, `owner_id` |

Unknown formats return 422 and unknown revisions 404. Each record placed in a file passes the caller's visibility rules; a
linked record the caller cannot open is named as unavailable without its details. Files are built in memory, so there are no
temporary files to clear. Exports are audited and share one hourly limit.

## Scheduler

`python -m app.jobs loop` runs every 15 minutes (`once` runs a single pass for platform cron).
A transaction-scoped advisory lock means only one runner executes at a time. Per workspace it:

1. generates obligation occurrences up to 60 days ahead. This is idempotent: it is keyed on
   `(obligation, sequence)` and `(obligation, due_date)`, with a per-obligation advisory lock,
2. sends due-soon and overdue reminders for occurrences, actions, document reviews and review rounds.
   Every notification carries a dedupe key, so repeats create nothing,
3. purges expired demo workspaces, sessions and old rate events.

Each job run is stored in `scheduled_runs` (status, counts, error) and visible to the demo administrator.
A failure in one workspace is recorded and the run continues.

## Observability

JSON logs with a per-request `request_id`, also returned in the `X-Request-ID` header and every error
body. Secret-looking keys are redacted. `/api/v1/health/live` and `/api/v1/health/ready` report DB
connectivity, schema version and the last scheduler run. Security headers: CSP (`script-src 'self'`),
`frame-ancestors 'none'`, nosniff, Referrer-Policy, Permissions-Policy, COOP, HSTS in production.
