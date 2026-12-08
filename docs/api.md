# FunDora API integration

OpenAPI at `/openapi.json` and Swagger at `/docs` describe implemented request/response schemas. IDs are opaque strings; timestamps are UTC ISO-8601. Authentication uses same-origin cookies rather than bearer tokens in image/report URLs.

Errors use `{error:{code,message,field_errors?},request_id}`; `field_errors` maps field paths to validation codes without echoing patient information or passwords. Lists use `{items,total,page,page_size}` with page size 1–100.

## Authentication

| Method/path | Input | Result |
|---|---|---|
| `POST /api/auth/login` | JSON `username,password`; exact `Origin` header | `{user:{id,name,role}}`, session + CSRF cookies |
| `GET /api/auth/me` | Session cookie | Current user |
| `POST /api/auth/logout` | Origin and CSRF headers | 204; invalidates server session |

For authenticated mutations, echo the `dr_csrf` cookie in `X-CSRF-Token`. Browser fetch sends Origin automatically. Non-browser clients must explicitly supply it. All private routes require an active account; reviewer/admin roles additionally gate clinical review and workflow approval.

## Screening and records

| Method/path | Contract |
|---|---|
| `POST /api/screenings` | Multipart `left?`, `right?`, `patient_ref?`, `consent_recorded=true`; at least one image; HTTP 202 |
| `GET /api/screenings` | `status`, `review_status`, `grade`, `referral`, `q`, `page`, `page_size`; q searches patient reference |
| `GET /api/screenings/{id}` | Screening, per-eye analysis, recommendation and review history |
| `GET /api/patients` | `q`, `page`, `page_size`; paginated `{id,reference,screenings,last_screened_at,last_status}` |
| `GET /api/patients/{id}/screenings` | Internal patient ID; `page`, `page_size` |
| `GET /api/images/{id}/original` | Authorized normalized/masked RGB PNG |
| `GET /api/images/{id}/cam` | Authorized RGBA PNG; 404 `cam_unavailable` if absent |
| `GET /api/screenings/{id}/report.pdf` | Current stored results/review as PDF; 409 while images are processing |
| `POST /api/screenings/{id}/reviews` | Reviewer/admin; `expected_revision,eye_results:[{image_id,grade,comment}],referral_status,comment` |
| `GET /api/model` | Readiness, supported grades, versions, thresholds, calibration status, metrics and limitations |
| `GET /api/health` | Minimal process health; does not certify model readiness |

Screening statuses: `queued`, `processing`, `completed`, `partially_failed`, `failed`. Eye statuses: `queued`, `processing`, `completed`, `failed`. A completed eye can be ungradable; in that case disease fields are null. Operational failure has an error object and no prediction. `eyes` is an array with explicit `left`, `right` or `unknown` laterality.

Review submission must include every image exactly once and match the current revision; stale requests return 409. AI outputs remain unchanged, and every review is appended. Referral workflow states are `none`, `referred`, `seen`, `declined`; these record clinician workflow actions, not AI diagnoses.

## Batch

`POST /api/screenings/batch` accepts multipart `files[]`, `consent_recorded=true`, and a JSON string `manifest`:

```json
[{"index":0,"patient_ref":"CASE-01","eye":"left"},{"index":1,"patient_ref":"CASE-01","eye":"right"}]
```

Each file index must appear exactly once. Limit: 50 images. Each batch item creates an individual screening; use the two-eye upload route for a combined left/right session. The API never guesses identity or laterality from filenames. Structural manifest errors reject the batch; individual invalid images become failed items while other items proceed.

`GET /api/batches/{id}` returns inline items and counts. `completed` counts successful screenings; `failed` counts failures; their sum is processed progress. `GET /api/batches/{id}/results.csv` exports records with spreadsheet-formula protection.

## Agents and Copilot

- `GET /api/screenings/{id}/agent-run`: safe tool audit summaries, phase and whether the graph awaits review.
- `POST /api/screenings/{id}/workflow/resume`: reviewer/admin only, JSON `{review_id,expected_revision}` referencing a real current review. A bare approval flag cannot bypass review.
- `GET /api/followups?status=`: up to 100 recent internal follow-up records. No external messages are sent.
- `GET /api/copilot/status`: provider/model availability; missing local or remote model does not prevent screening.
- `POST /api/copilot/messages`: JSON `{conversation_id?,screening_id?,message}`; SSE events for conversation, text, tools, drafts, errors and completion. Drafts do not mutate records.

Read-only service functions in `app/services.py` accept `(db,user,...)`, recheck active clinic membership and are shared with Copilot. They return stored facts; Copilot has no write tool.

## Analytics

`GET /api/analytics?from=&to=` uses timezone-aware ISO timestamps and a start-inclusive/end-exclusive window. `screenings`, referral/review distributions and daily counts count screenings. `images`, ungradable count and grade distribution count individual images. No synthetic rows are inserted by the backend. Use a separate test/demo database so test activity cannot appear as clinical activity.

Patient navigation uses `GET /api/patients` with 25-row pages, rather than deriving patients from a truncated screening list. `screenings` is the full stored count for that patient. `last_status` describes processing, not a disease grade; follow the patient link for eye-specific results. Searching resets pagination to page 1.

The isolated browser contract checks are in `frontend/e2e/patients.spec.ts`. Build the frontend first, then run `npx playwright test patients.spec.ts` from `frontend/`. These tests use explicit test-only responses and do not read or write the demo database. They complement backend HTTP tests; they do not establish real-model accuracy.
