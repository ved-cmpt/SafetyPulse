# QA and test report

Results come from real runs on one development machine (Windows 11, Docker Desktop, PostgreSQL 17 in Docker, Python 3.12,
Node 24) on December 22 and 23, 2026. Nothing is mocked between the API and the database.

## Latest results

| Check | Result |
|---|---|
| Backend tests against PostgreSQL | **131 passed** |
| Frontend unit tests | **41 passed** in 10 files |
| Browser tests (Chromium) against the production image | **24 passed**, retries disabled |
| Ruff lint and format, mypy, ESLint, TypeScript | no problems |
| Migrations: empty database, down to base and up again, model drift check | passed |
| Migration 0002 to 0003 on a copy of a database with real demo rows | passed; no rows lost |
| Clean clone started from the README on other ports | started; 10 case and workbook browser tests passed |
| `npm audit --omit=dev` | 0 vulnerabilities |
| `pip-audit --strict` on the locked runtime set | none, with one documented exception (below) |

**Audit exception.** CVE-2026-137940 affects the `ImageMath` module of Pillow 13.0.0. No fixed release is listed. Pillow is needed by the
PDF and PowerPoint libraries. The app never loads that module and accepts no images, and a test checks that it stays unloaded.
The exception names this one ID and should be removed when a fix is released.

## Requirements

Working means implemented and covered by the evidence named. Section numbers refer to
[PROJECT_SPEC.md](PROJECT_SPEC.md).

| Requirement | Status | Evidence |
|---|---|---|
| FR-01 Landing page, shell, navigation | Working | browser tests: smoke, mobile and keyboard, landing accessibility; checked at 1440 and 390 px |
| FR-02 Programs | Working | `test_programs_obligations.py` |
| FR-03 Obligations and evidence | Working | `test_programs_obligations.py`, journey 1 |
| FR-04 Controlled documents | Working | `test_documents_reviews.py`, journey 2 |
| FR-05 Stakeholder reviews | Working | `test_documents_reviews.py`, journey 2 |
| FR-06 Committees and meetings | Working | `test_committees_actions.py`, journey 3 |
| FR-07 Actions and improvements | Working | `test_committees_actions.py`, `test_changes_improvements.py` |
| FR-08 Change management | Working | `test_changes_improvements.py`, journey 4 |
| FR-09 Notifications and audit | Working | `test_jobs.py`, `test_sessions_security.py` |
| FR-10 Dashboard, reports, workbook | Working | `test_exports_reporting.py`, `workbook.spec.ts` |
| Roles, scope, workspace isolation | Working | `test_isolation_scope.py`, two-session browser test |
| Seed data, scheduled jobs, hosting mode | Working | `test_seed.py`, `test_jobs.py`, `test_hosting.py` |
| Public deployment | Live | [safetypulse-bk82.onrender.com](https://safetypulse-bk82.onrender.com); the test suites ran locally, see [Hosted configuration](#hosted-configuration) |
| Open and completed improvement cases, separate codes | Working | `test_cases.py`, `case.spec.ts` |
| Case timeline, blocked reasons, next person | Working | `test_starting_case_can_be_worked_to_the_follow_up_gate`, `case.spec.ts` |
| Outcome stays pending until follow-up ends | Working | same test; no shortcut exists |
| Feedback tied to a revision, answered by someone else | Working | `test_feedback_is_tied_to_a_revision_and_answered_by_someone_else` |
| Draft communications, never sent | Working | `test_communications_are_drafts_with_version_checks` |
| Documentation completeness: 3 of 4 is 75%, pending rows change nothing, zero is N/A | Working | `test_completeness_counts_each_reviewed_attempt_once` |
| Action verification rate unchanged | Working | `test_verification_rate_is_not_affected_by_completeness` |
| Due yesterday is overdue, due today is not | Working | `test_overdue_starts_the_day_after_the_due_date` |
| Review queue with overlapping flags, records counted once | Working | `test_queue_flags_overlap_but_records_are_counted_once` |
| Workbook tables, typed cells, charts, check formulas, review date | Working | `test_exports_reporting.py`; recalculated in LibreOffice |
| Proposal and packet (Word, PDF), briefing (PowerPoint, PDF), templates | Working | `test_document_exports.py`, every page inspected |
| Drafts and other workspaces refused in files | Working | `test_every_record_in_a_file_is_checked`, `test_files_do_not_cross_workspaces` |
| Finalized minutes unchanged after later edits | Working | `test_regenerated_files_follow_the_records_but_finalized_minutes_do_not_change` |
| Same figures in the app and every format | Working | `test_completed_case_agrees_across_app_and_every_format` (`OBS-101`, `ACT-101`) |
| Example set | Working | [`portfolio/SafetyPulse/`](../portfolio/SafetyPulse/) |

## Generated documents

| Check | Result |
|---|---|
| Page images of the example Word, PDF, PowerPoint and Excel files | inspected; clipped text, split headings and misaligned cells were fixed and the changed pages checked again |
| Workbook recalculated in LibreOffice | 53 formulas, no errors, every server check reads "Agrees" |
| Review date moved from December 22 to January 15 | overdue actions 4 to 14, the same as a separate count of the `Actions` sheet; the snapshot checks did not change |
| Microsoft Word, Excel and PowerPoint | **not tested**; files were opened with LibreOffice and the Python libraries only |

## Backend

The suite builds its database through the real migrations and freezes the clock at 2026-12-15 18:00 UTC. Most tests use the
HTTP API through their own seeded workspace, with real cookies, CSRF and transactions.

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
| Formula injection, XLSX reopen/headers/filters/count reconciliation | `test_exports_reporting.py`: reopen with openpyxl, sheet order, frozen panes, named tables, formulas only on the two check sheets, quote-prefixed dangerous text, Overview KPIs equal dashboard values, row counts equal API/DB counts, scoped and filtered exports, empty-period notes and N/A, CSV neutralization, export rate limit and audit |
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

## Browser tests

Run against the production image: `E2E_BASE_URL=http://localhost:8010 npx playwright test`.

| Spec | What it covers |
|---|---|
| `journeys.spec.ts` | evidence, procedure revision, committee action and change request, each with the people who must be independent |
| `case.spec.ts` | landing page to case in one click, guided steps, returned and verified attempts, queue, all seven downloads, automated accessibility checks |
| `workbook.spec.ts` | a filtered workbook compared with the figures and registers on screen |
| `permissions.spec.ts` | controls and API refusals for each role |
| `session-and-a11y.spec.ts` | two isolated visitors, CSRF, phone drawer, skip link, focus, Escape |
| `forms.spec.ts`, `smoke.spec.ts` | create forms, and every page without console errors |

A run can fill the limit of 200 active workspaces. Set `DEMO_MAX_ACTIVE_WORKSPACES` higher when running the suite repeatedly.

## Known limitations

* The test suites and measurements ran locally, not against the live site on Render and Neon.
* Office files were not opened in Microsoft 365.
* Browser tests use Chromium only. No screen reader was used; accessibility rests on automated checks, markup and keyboard
  tests.
* Evidence is a text reference, not a file upload. Notifications stay in the app.
* The audit log is application history. It is not tamper-proof or certified.
* In the open case, the effectiveness result cannot be reached in one session, because the follow-up period lies ahead.

## Hosted configuration

The production image was run as one container with a 512 MB limit behind an HTTPS proxy, with an empty
PostgreSQL database that required TLS, and with the settings in `render.yaml`.

| Check | Result |
|---|---|
| Browser journeys against that container (first release) | 13 passed |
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

The document exports were measured later with the same 512 MB limit and half a CPU. One visitor, then three at once, each
downloaded all documents for both cases:

| Measure | Result |
|---|---|
| Peak memory | 185 MB, no out-of-memory kills or restarts |
| One document | 2.1 to 5.9 s |
| Workbook | 3.7 to 5.7 s |
| Temporary files left behind | none |

These figures come from a local simulation, not from Render and Neon. The app is now live at
[safetypulse-bk82.onrender.com](https://safetypulse-bk82.onrender.com).
