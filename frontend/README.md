# SafetyPulse frontend

React 19 + TypeScript + Vite single-page app for the SafetyPulse demo. All data comes from the FastAPI
backend under `/api/v1`; the browser holds no secrets (an HttpOnly session cookie plus a CSRF token
mirrored into the `X-CSRF-Token` header on unsafe requests).

## Scripts

| Command | Purpose |
| --- | --- |
| `npm run dev` | Vite dev server on http://127.0.0.1:5173, proxying `/api` to `VITE_API_PROXY` (default `http://127.0.0.1:8002`) |
| `npm run build` | Type-check and build to `dist/` (served by the API container from `/app/static`) |
| `npm run preview` | Serve `dist/` on port 5173 with the same `/api` proxy |
| `npm run lint` / `npm run typecheck` | ESLint and `tsc -b` |
| `npm test` | Vitest unit and component tests (jsdom) |
| `npm run e2e` | Playwright tests against a running API + frontend (`E2E_BASE_URL`, default `http://127.0.0.1:5173`) |
| `npm run gen:api` | Regenerate `src/lib/api-types.ts` from `openapi.json` |

## Running the end-to-end tests

1. Start the API: from `backend/`, `uv run uvicorn app.main:app --port 8002`.
2. Build and serve the frontend: `npm run build && npm run preview` (or `npm run dev`).
3. `npx playwright install chromium` (once), then `npm run e2e`.

Each test starts its own private demo workspace. One full run creates about 14 demo sessions; the API
allows 30 per IP per hour by default, so for repeated local runs start the API with
`DEMO_SESSIONS_PER_IP_PER_HOUR=1000`.

## Layout

- `src/app` – providers, session/persona handling, routes and the application shell
- `src/lib` – API client, generated types, formatting, permission hints, Markdown sanitising, diffs
- `src/components` – UI primitives, workflow `TransitionBar`, forms, domain widgets (diff, audit timeline)
- `src/features/*` – one folder per module (dashboard, programs, obligations, documents, reviews,
  committees/meetings, actions, changes, improvements, reports, notifications, admin, guide, search)
- `e2e` – Playwright specs (journeys, permissions, workbook, isolation, mobile and keyboard checks)

Permission checks in the UI only decide which controls to show; the API enforces every rule.
