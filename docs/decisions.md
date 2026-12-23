# Design decisions

Short records of choices where the requirements left room for interpretation.

### D1. FastAPI serves the SPA (same-origin gateway)
A separate reverse proxy (nginx/Caddy) would add a container and configuration without adding any
behaviour the demo needs. FastAPI serves `/assets/*` and falls back to `index.html` for client routes,
so the browser sees one origin. That means no CORS, `SameSite=Lax` cookies and simple CSRF. A
platform's TLS-terminating proxy sits in front in production. `FORWARDED_ALLOW_IPS` limits which
proxies are trusted for client IPs.

### D2. One seeded workspace per visitor instead of shared demo data
Visitors can approve, publish and close records without affecting anyone else. Seeding takes about
1.2 s warm and runs inside the session-creation request. Workspaces expire after inactivity, and the
scheduler purges them. The seed data is shifted relative to "today" so overdue and upcoming items
always look current.

### D3. Workflow commands, not status fields
Clients never `PATCH` a status. Each change is `POST …/transitions {transition, expected_version,
reason}`. Services validate the transition, role, scope and independence, then write the audit
event. This keeps gates testable in one place and makes the audit trail meaningful.

### D4. Optimistic concurrency plus row locks
Every mutable record has an integer `version`. Clients send `expected_version`, and a mismatch returns
`409 version_conflict` ("reload and retry"). Transitions additionally lock the row (`FOR UPDATE`).
Two concurrent publishes therefore serialize: one succeeds and the other gets 409. The integration
suite tests this with real threads.

### D5. Review decisions bind to a content hash
A reviewer approves the SHA-256 of the exact content they saw. If the draft changes or a new round
starts, older decisions cannot be replayed (`stale_version`). Publication requires an approved round
whose hash matches the revision. Request-changes is the "rejection" outcome. The author edits and
resubmits, which creates a new round, and earlier rounds stay visible.

### D6. Closure exceptions are narrow
A change request can close with a manager's *documented exception* only for **document revisions**
that are still unpublished (for example, deferred to an annual review). Required actions must always
be verified or formally canceled with a reason. The effectiveness review is always required. This
keeps the exception honest and auditable.

### D7. Improvement results must be comparable
A measured result must use the baseline's unit (case-insensitive) and a window within ±25 % of the
baseline window's length, and it must start after the baseline ends. This stops "before/after"
comparisons on different scales from being presented as improvement.

### D8. Change versions are frozen, not edited
A change proposal is edited freely in draft. HSE coordination completes the impact assessment on the
same version. When the version is sent for stakeholder review it is frozen, and a trigger enforces
that. Requested changes produce a new version, so reviewers always see what they approved.

### D9. Reset from any persona
Reset is a property of the visitor's sandbox, not a business permission. Any persona can reset after
explicit confirmation. The session moves to a new seeded workspace and the old one is deleted.

### D10. Enums as checked VARCHAR
Native PostgreSQL enums are awkward to evolve in Alembic. `VARCHAR` plus `CHECK` keeps the same
integrity with simpler migrations.

### D11. One metrics implementation
The dashboard, reports and workbook Overview call the same `metrics.compute()`, so the exported KPIs
reconcile with what the user saw. Status cards are "as of now" (current backlog). Rates are "in
period" and show their numerator and denominator. A zero denominator shows `N/A`.

### D12. Application clock for all timestamps
`created_at`/`updated_at` default to `clock.utcnow()`, with a database default only as a fallback.
Business rules, reports and tests then agree on what "now" is. Tests run against a frozen clock.

### D13. Synthetic evidence only
Evidence is recorded as a fictional reference and summary text. There are no file uploads, so the
public demo cannot be used to host real documents. Requirements allow "synthetic text or bounded
private storage", and text is the safer option.

### D14. No email, SSO or external integrations
The notification inbox is in-app only. The optional "external reference" fields are free text,
labelled as fictional, and are not links to another system.

### D15. TypeScript 6.0
The typescript-eslint release used for linting supports TypeScript < 6.1, so the frontend pins
TypeScript 6.0.3 rather than the newest major version.

### D16. One content model, several renderers
Word, PDF and PowerPoint are written from the same structured content, and the workbook from the same metrics service. PDFs
come from reportlab because an office suite would not fit in a 512 MB container. The PDFs embed Liberation Sans; Word and
PowerPoint name Arial, which has the same widths.

### D17. A case links records and stores no status
Copying statuses into a case would let the story and the records drift apart. The case page reads them each time.

### D18. Evidence is required to verify an action
A reviewer cannot verify an action whose latest submission has no evidence reference. They return it with a reason. A verified
action can be reopened, and the earlier attempt and decision stay on the record.

### D19. Results wait for the follow-up period
A change or improvement in a case cannot record its outcome before the follow-up period ends. The open case therefore stays
pending, and the demo has no shortcut around it.

### D20. Stored formula results only in the committed example
Downloads carry formulas for a spreadsheet program to calculate. The committed workbook also stores results calculated by
LibreOffice, so that simple viewers show them.
