# FunDora backend

The backend serves a single clinic. Active staff can read its records; only reviewers/admins can record reviews and approve workflow completion. There is no public registration, default password or cross-clinic tenancy model.

## Run locally

From `backend/`, install `.[test,agents]` and the versions in `../ml/requirements.txt`, create `data/`, then run:

```bash
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli YOUR_USERNAME --name "Your Name" --role reviewer
DR_ORIGIN=http://localhost:5173 .venv/bin/uvicorn app.main:create_app --factory --port 8000 --workers 1
```

The CLI reads a password interactively. Environment variables are read from the process, not automatically from `.env`. See the root `.env.example`. When serving the compiled frontend from FastAPI, set `DR_FRONTEND_DIR=../frontend/dist` and `DR_ORIGIN=http://localhost:8000` instead of using Vite.

Run Alembic before restarting after backend schema changes. Migration `0003` tracks workflow completion separately from image completion. It preserves existing records and does not resubmit old terminal screenings for inference.

## Storage and processing

- SQLAlchemy stores users, hashed server sessions, patient references, screenings, image references, immutable model predictions, version metadata, append-only clinician reviews, audit events, batches, tool actions and follow-up state.
- SQLite is the local default. PostgreSQL URLs require the `postgres` extra and its driver. PostgreSQL itself has not been exercised in this workspace.
- `DR_STORAGE_DIR` contains normalized RGB PNGs and aligned RGBA CAMs. Images are decoded and validated, EXIF is removed, and the inference adapter masks outside-retina pixels before storage. Pixel masking cannot guarantee removal of text inside the retina.
- A database queue and LangGraph checkpoints drive one local worker. Inference completion and workflow completion are separate states, so a restart after inference can still reach the clinician checkpoint. Startup resumes queued/running workflows; clinician interrupts remain paused.
- Exactly one backend process is supported. A filesystem lock rejects a second worker using the same data directory. The checkpoint database is SQLite even when the record database is PostgreSQL; it must remain on a persistent local volume. Horizontal scaling needs a shared durable checkpointer, job leases and a shared rate limiter.
- Tool calls have at most two attempts. A failed model is an operational error, never an ungradable image. Ungradable images suppress disease predictions. Results identify the model and preprocessing versions.
- Triage currently queues clinician review; automated medical urgency and rescreen intervals are not enabled. See [clinical-policy.md](clinical-policy.md).
- Reports are regenerated from current stored records on download, including review revision and preserved AI output. The graph checks that a preliminary report can be generated before pausing for review. Follow-up tracks pending/completed workflow status without contacting anyone.

## Security boundaries

Session cookies are HttpOnly/SameSite=Strict; the readable CSRF cookie must be echoed as `X-CSRF-Token` on authenticated mutations. Every mutation also requires the configured `Origin`. Secure cookies and HTTPS are mandatory for non-local origins. Passwords use salted PBKDF2; sessions store token hashes and expire after eight hours. Sign-in attempts are limited per peer in the single process.

Upload limits are 10 MiB and 20 million decoded pixels per image, JPEG/PNG only, at most 50 batch images. Deploy behind a reverse proxy with request-body/time limits as well; the current ASGI multipart parser spools files before per-file validation. No files are served from a public uploads directory.

This prototype does not implement patient retention/deletion administration, organizational tenancy, regulatory certification or encrypted backups. Treat the database, image directory and LangGraph checkpoint file as private medical data. Use encrypted storage and restrict filesystem access in deployment. Copilot defaults to local Ollama; choosing a remote provider sends retrieved case text to that provider.

## Verification

```bash
PYTHONPATH=. .venv/bin/python -m pytest tests app/copilot -q
```

Core tests cover hashing, input limits, metadata removal, probabilities, real SQL persistence, PDF generation, immutable predictions, approval, retries, ungradable branching, checkpoint restart and migrations. Test-only inference fixtures are clearly isolated under `tests/`; the runtime has no prediction stub.

Normal pytest can hang in the upstream Starlette/AnyIO TestClient portal in the Codex sandbox, reproduced with an empty app. The optional sandbox runner below resolves that wakeup stall and has executed the full backend/Copilot suite locally. Browser checks remain separate; use isolated fixtures rather than the demo database.

## Container deployment

The root `Dockerfile.backend` builds the frontend and serves it with the API at one origin. It runs as a non-root user, uses CPU inference, mounts model artifacts read-only, and persists database/images/checkpoints in a named volume.

```bash
# From repository root, after ml/models/CURRENT and the matching artifacts exist:
docker compose up --build -d
docker compose exec fundora python -m app.cli YOUR_USERNAME --name "Your Name" --role reviewer
```

Open `http://localhost:8000`. The compose binding is loopback only. Container builds require network access to fetch dependencies; no Docker binary is installed in the current Codex environment, so build/run remains unverified.

Ollama on the host must be reachable from the container at `host.docker.internal:11434`. A service bound exclusively to host loopback may not be reachable through the bridge. Configure a restricted host interface/firewall or keep the Copilot disabled; do not expose an unauthenticated Ollama service publicly. Native development can use `http://127.0.0.1:11434` directly.

For a remote deployment, put an HTTPS reverse proxy in front, set `DR_ORIGIN` to that exact origin and `DR_SECURE_COOKIES=true`, preserve the original Origin header and disable response buffering on Copilot SSE. Keep a single backend worker. The compose file intentionally does not provision TLS or publish the service to all interfaces.

Back up the entire persistent data volume while the service is stopped, and retain the corresponding immutable model versions. Do not copy only the record database: images and workflow checkpoints are also required. Account creation and migrations run inside the same container environment as the service.

## Keep browser test data out of the demo

The isolated browser launcher builds the frontend in a temporary directory, applies migrations to a temporary database, and uses its own loopback port and image store. Launch it from the repository root with `frontend/e2e/run_isolated.sh`. To check the two patient-page fixture scenarios alone on a browser-capable machine, run `cd frontend && npm run build && npx --no-install playwright test patients.spec.ts`. They intercept requests inside the browser and require no running demo server.

### Backend and real-model verification

From the repository root, run the complete local suite with decoded images and the configured ensemble present.

```sh
DR_TEST_REAL_MODEL=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONPATH=backend PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 backend/.venv/bin/python backend/tests/run_sandbox.py backend/tests backend/app/copilot backend/app/inference/test_parity.py -q
```

42 tests passed on the `t053` release with `fundora-serve-2`. The live test signs in, uploads one decoded training image and lets the normal background worker reach clinician review. It checks the real grade, aligned Grad-CAM, model hashes, recorded pipeline version, review/resume, PDF, history counts and immutable prediction. A separate five-image parity test compares the stored weights through both code paths for grade, DME and gradability. Both checks use the training images for functional verification. Medical performance estimates are in [the ML evaluation](ml.md#current-release-and-external-evaluation).

The sandbox runner adds a 10 ms event-loop heartbeat for the restricted environment. Normal pytest works on hosts where the TestClient portal wakes normally. Omitting `DR_TEST_REAL_MODEL=1` skips the opt-in HTTP model test. On this runner Chromium startup and loopback socket creation are restricted. The isolated harness exits before running browser tests if server startup fails.
