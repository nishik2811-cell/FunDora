# Setup, configuration and deployment

Everything needed to run FunDora locally, demo it publicly, test it, and deploy it.

## Quick start (local)

Requirements: Linux or macOS, Python 3.12+ (tested on 3.14), Node 20+ (tested on 24). Optional: an NVIDIA GPU for
training, and [Ollama](https://ollama.com) for the free local Copilot.

### 1. Get the model

Model weights are not stored in git (about 240 MB). Either:

- **Download** `fundora-model.zip` from this repository's **Releases** page and unzip it into `ml/models/`, or
- **Train** it yourself (needs the hackathon parquet and a Kaggle token for APTOS, and OIA-DDR; see [ml/models/README.md](ml/models/README.md)
  and [docs/ml.md](docs/ml.md)):

```bash
cd ml
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
.venv/bin/python decode.py /path/to/dr-training-dataset.parquet data
.venv/bin/python fetch_aptos.py /path/to/storage/aptos
.venv/bin/python fetch_ddr.py /path/to/ddr.zip /path/to/storage/ddr   # OIA-DDR; download steps are at the top of the script
.venv/bin/python finetune.py cv efficientnet_b0.ra_in1k --size 384 --epochs 25 --bs 16 --seeds 3 --extra /path/to/storage/aptos,/path/to/storage/ddr/ddr_train --tag b0_384_aptos_ddr_s3 --save
.venv/bin/python finetune.py export b0_384_aptos_ddr_s3   # then write the printed version into models/CURRENT
```

For GPU training, install torch from the CUDA index that matches your driver instead of the CPU one. Training picks up
CUDA automatically. Without a model in `ml/models/`, the app runs but refuses uploads, and nothing is ever graded by a
placeholder.

### 2. Backend

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -c constraints.txt -e '.[test,agents]'   # constraints.txt = the versions CI tests
.venv/bin/pip install -r ../ml/requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
mkdir -p data && .venv/bin/alembic upgrade head
.venv/bin/python -m app.cli YOUR_USERNAME --name "Your Name" --role reviewer   # prompts for a password
DR_ORIGIN=http://localhost:5173 PYTHONPATH=. .venv/bin/uvicorn app.main:create_app --factory --port 8000
```

Roles: `screener` (upload, view), `reviewer` (also reviews), `admin`. API docs: http://localhost:8000/docs.

Run Alembic again before restarting after backend updates. Use one backend worker; the local durable queue/checkpointer does not support multiple application processes. Detailed setup, security boundaries and recovery: [docs/backend.md](docs/backend.md).

### 3. Frontend

```bash
cd frontend
npm install
npx vite        # http://localhost:5173 (proxies /api to :8000)
```

### 4. Retina Copilot (optional)

The free local option, where no data leaves the machine:

```bash
ollama pull qwen3:8b
ollama serve
```

The backend uses Ollama automatically when no Anthropic key is set. To use Claude instead, set `ANTHROPIC_API_KEY` in
the backend's environment. Without either, the Copilot shows as off and everything else works.

## Public demo (laptop + Cloudflare Tunnel)

For a live demo, FunDora runs on the laptop (GPU, local Ollama Copilot, demo data) and a free Cloudflare quick tunnel
gives it a public HTTPS address. No account, router setup or open ports are needed.

1. Install `cloudflared` once, following Cloudflare's official instructions for your OS (Debian/Ubuntu `.deb`, or the
   `cloudflared-linux-amd64` binary from the cloudflare/cloudflared GitHub releases).
2. Stop the dev servers (only one backend may use the database).
3. Run:

   ```bash
   scripts/demo_public.sh
   ```

   It builds the frontend, serves it with `vite preview` (proxying `/api`), opens the tunnel, starts the backend with
   `DR_ORIGIN=<tunnel URL>` and `DR_SECURE_COOKIES=true`, and prints the public URL after the app responds through it. If Cloudflare fails to issue an address
   three times, the demo stays available on the laptop at `http://127.0.0.1:4173`. Ctrl+C stops it. Run the launcher
   again to request a public link. Logs are in `scripts/.demo-logs/`.

The tunnel needs **outbound port 7844** (UDP or TCP) to Cloudflare. Some campus and office networks block it, which
shows up as Cloudflare error 1033 and `Allow outbound ... port 7844` in `scripts/.demo-logs/tunnel.log`. On such a
network, use another connection (a phone hotspot works) or ask the network admin.

The URL changes on every run, and anyone who has it reaches the sign-in page. Use test accounts and demo images only,
never real patient data. Keep the laptop awake and on power during the demo.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DR_DATABASE_URL` | `sqlite:///./data/screenings.db` | Database (Postgres: install the `postgres` extra) |
| `DR_STORAGE_DIR` | `data/images` | Private image storage (served only through authorised endpoints) |
| `DR_ORIGIN` | `http://localhost:8000` | The UI origin allowed for mutations. Use `http://localhost:5173` with the Vite dev server |
| `DR_SECURE_COOKIES` | `false` | Must be `true` (with an HTTPS origin) for any non-local deployment |
| `DR_FRONTEND_DIR` | (unset) | Optional compiled frontend directory; serves the UI from the backend origin |
| `DR_MODEL_DIR` | `ml/models` | Model artifacts (`CURRENT` names the served version) |
| `DR_COPILOT_PROVIDER` | auto | `ollama` or `anthropic`. Auto picks Anthropic if a key is set, else Ollama |
| `DR_COPILOT_OLLAMA_MODEL` | `qwen3:8b` | Local Copilot model |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama server |
| `DR_COPILOT_MODEL` | `claude-opus-5-5` | Anthropic Copilot model |
| `ANTHROPIC_API_KEY` | (none) | Enables the Anthropic Copilot. Set it in the environment and never commit it |

## Tests

```bash
cd backend && PYTHONPATH=. .venv/bin/python -m pytest app tests -q   # backend, Copilot and train/serve parity tests
cd frontend && npx playwright install chromium                        # once
cd frontend && e2e/run_isolated.sh                                    # end-to-end tests on a throwaway database
```

CI (`.github/workflows/ci.yml`) runs on every push to `main` and every pull request: backend and API tests, ML inference
contract tests, migrations, an OpenAPI drift check, and frontend lint and build. It needs no secrets or model weights;
the weight-dependent tests (`test_live_inference`, `test_parity`) and the end-to-end tests run locally only.

The end-to-end tests drive the real app and model: upload both eyes, check results, review, and download the PDF;
reject a corrupt image; mark a non-fundus image ungradable. `run_isolated.sh` starts its own backend and frontend on a
temporary database (ports 8000 and 5173 must be free), so test data never reaches your real one.

## Deployment (backend-owned)

`Dockerfile.backend` builds the React frontend and packages it with the API. `docker-compose.yml` keeps private data in a named volume and mounts `ml/models/` read-only. From the repository root:

```bash
docker compose up --build -d
docker compose exec fundora python -m app.cli YOUR_USERNAME --name "Your Name" --role reviewer
```

Open `http://localhost:8000`. See [docs/backend.md](docs/backend.md) for local Ollama connectivity, HTTPS configuration and backup instructions. The container build/run has not been verified. The native application remains the tested demonstration path.
