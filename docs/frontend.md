# Frontend

React 19 + TypeScript + Vite, Tailwind CSS v4, React Router, TanStack Query, Recharts, Lucide icons. Owner: Claude.

## Run

```bash
cd frontend
npm install
npx vite            # http://localhost:5173, proxies /api to http://localhost:8000
```

Run the backend with `DR_ORIGIN=http://localhost:5173` so its CSRF origin check accepts the dev server
(see `.claude/launch.json` for both commands). `npx vite build` writes `dist/`.

Local test accounts: `cd backend && PYTHONPATH=. .venv/bin/python ../frontend/e2e/seed_users.py`
writes generated passwords to `frontend/e2e/test-users.env` (gitignored; SQLite dev database only).

## Design system

Identity: a clinical instrument. Cool mineral paper for records, a dark capture pane for fundus images (like the
camera's own screen), and fluorescein teal as the single accent. Tokens live in `src/index.css` (`@theme`).

| Token | Use |
|---|---|
| `paper` / `sheet` | page ground / raised record surfaces |
| `ink`, `ink-2`, `ink-3` | text hierarchy |
| `accent` (#0b7a68) | primary actions, focus ring, links |
| `pane` | image viewer background |
| `g0`–`g3`, `gx` (+ `-wash`) | ordered severity scale (none → severe/PDR) and "unassessed". Used only for grades. |

- **Type:** Atkinson Hyperlegible Next, designed by the Braille Institute for low-vision readers. Noto Sans Devanagari
  is the Hindi fallback, and tabular numerals are on globally. Scale: 1.2 ratio (`text-display` … `text-micro`), and weight carries hierarchy.
- **Shape:** 3 px controls, 6 px sheets. Borders, not shadows.
- **Grades never rely on colour alone:** `GradeChip` adds a 0–3 tick rank, and every chart has text labels.
- **Signature element:** `GradingRuler` draws the model's score for each grade on the ICDR scale with the referral
  boundary between mild and moderate, so a spread-out (uncertain) result is visible at a glance.

## Structure

```
src/api/        client.ts (fetch + CSRF + error envelope), queries.ts (TanStack hooks), types.ts, schema.d.ts (generated)
src/components/ ui.tsx (Button, Sheet, GradeChip, StatusTag, Field, Empty, ErrorNote…), AppShell, FundusViewer,
                GradingRuler, AgentTimeline, ReviewPanel, ScreeningTable, Copilot
src/pages/      Landing, Login, Dashboard, NewScreening, Results, ReviewQueue, Patients, PatientHistory,
                Analytics, Batch, Model, Settings
src/i18n.tsx    English + Hindi copy (Hindi clinical text is flagged as not yet clinically reviewed)
```

Regenerate API types after backend schema changes:

```bash
cd backend && PYTHONPATH=. .venv/bin/python -c "import json; from app.main import create_app; from app.config import Settings; json.dump(create_app(Settings(database_url='sqlite://'), run_worker=False).openapi(), open('../frontend/src/api/openapi.json','w'), indent=1)"
cd ../frontend && npm run api:types
```

## Behaviour notes

- Screening submission is asynchronous (HTTP 202). Results and batch pages poll until every image is terminal.
- `model_unavailable` is shown as a system problem, never as a bad photo.
- Saving a review resumes the orchestrator's clinician-review interrupt through `POST /workflow/resume` with the saved
  review's id and revision. The original AI output is never edited.
- The Copilot drawer streams SSE from `/api/copilot/messages` and shows each record lookup it made. Drafts are copy-only.
- Patient history shows recorded grades over time (clinician grade where reviewed) and a before/after slider. It makes no
  progression predictions.
- Accessibility: skip link, visible focus, labelled controls, radio groups for segmented controls, `aria-live` for
  async status, reduced-motion respected, layouts down to 360 px.
