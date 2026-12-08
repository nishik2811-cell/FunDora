# FunDora: AI-assisted diabetic retinopathy screening

FunDora helps health workers and eye clinics screen retinal (fundus) photographs for diabetic retinopathy (DR).
Each photo goes through a quality check, a trained CNN grades it, Grad-CAM shows where the model looked,
uncertain or concerning cases go to a clinician, and every step is recorded. A Retina Copilot answers questions
from the recorded data.

Built for the IITK DHS hackathon problem
[Diabetic Retinopathy](https://cdis.iitk.ac.in/dhs/hackathon/diabetic-retinopathy).

> **Research prototype, not a medical device.** Results are screening aids. A clinician makes every decision.

## What it does

| Area | What's implemented |
|---|---|
| Screening | Upload one or both eyes (left/right kept separate), JPG/PNG validation, async processing, per-eye results |
| Quality gate | Deterministic checks (not a fundus, too dark, glare, blur, too little retina) plus a learned gradability head. Ungradable images get **no grade** and get retake advice |
| Grading | Fine-tuned EfficientNet-B0: referable DR score, 4-way grade (none / mild / moderate / severe-or-PDR), macular oedema score |
| Uncertainty | Flags results near the decision threshold, with no clear top grade, or unstable under mirroring. These go to review |
| Explainability | Grad-CAM heatmap aligned to the original image: overlay with opacity, side-by-side, zoom and pan. Labelled as model attention, **not lesions** |
| Agentic workflow | LangGraph orchestrator: quality → classify → explain → triage → clinician-review interrupt → report → follow-up, with bounded retries and a full audit trail |
| Clinician review | Review queue, confirm or correct per eye (five-stage ICDR grades), comments, referral status. The original AI output is never changed |
| Retina Copilot | Tool-using assistant that reads real records (read-only), labels recorded facts vs model predictions vs general information, and can only *draft* text |
| Records | Patient history with grade timeline and before/after comparison, batch upload (≤ 50 images) with CSV export, analytics from real data only, PDF reports |
| Privacy | Burned-in camera text (patient ID, eye, timestamp) is masked outside the retina before storage. Session cookies with CSRF, role-based access |
| Languages | English and Hindi. Hindi clinical wording is flagged as not yet reviewed by a clinician |

## Model results (honest version)

Training data: 204 images from 146 patients (a subset of the 1,022-image study), plus APTOS 2019 (3,662 images) in
training folds only. Evaluation uses nested 5-fold
cross-validation **grouped by patient**, so no patient is in both training and test. The architecture comparison below uses the original per-fold thresholds.

| Model | Referable-DR AUC | Sens / spec | Macular oedema AUC | Ungradable AUC | 4-grade weighted F1 | QWK |
|---|---:|---:|---:|---:|---:|---:|
| **EfficientNet-B0 + APTOS 2019, three seeds per validation fold** | **0.911** | 0.81 / 0.78 | **0.824** | 0.914 | 0.738 | 0.504 |
| EfficientNet-B0, 15-model ensemble (our data only) | 0.897 | 0.87 / 0.76 | 0.800 | 0.946 | 0.726 | 0.543 |
| EfficientNet-B0, single model (previous) | 0.850 | 0.83 / 0.55 | 0.813 | 0.916 | 0.694 | 0.459 |
| MobileNetV3-Large | 0.868 | 0.86 / 0.51 | 0.772 | 0.905 | 0.722 | 0.502 |
| ResNet50 | 0.721 | 0.88 / 0.49 | 0.671 | 0.707 | 0.626 | 0.110 |

The current local release is `efficientnet_b0-384-ens15-20261118-823cc532-t053` with inference pipeline `fundora-serve-2`. Its referable-DR score threshold is **0.53**. Nested evaluation of the threshold-selection procedure detected **127/143 referable images** and cleared **33/49 other graded images** (88.8% sensitivity, 67.3% specificity, F1 0.888). Performance on different cameras was lower. On the DeepDRiD challenge split the quality check accepted only **59/400 photos**. See the [evaluation and image-coverage breakdown](docs/ml.md#current-release-and-external-evaluation).

Extra training data from APTOS 2019 (training folds only; evaluation stays on our patients) made the model detect severe
NPDR/PDR for the first time (F1 0.40 vs 0.00) and lifted referable and DME AUC slightly. The earlier ensemble (3 seeds × 5 folds) was adopted because its referable-DR gain over the previous model is significant in a
patient-level bootstrap with no significant loss elsewhere; MobileNetV3, 512 px, B3 and ConvNeXt brought no significant gain. Known weaknesses: mild DR is not learned (7 training images), severe NPDR and PDR are
merged (7 images), and the reported 0.88 F1 benchmark lacks a verified matching endpoint and split. Full details: [docs/ml.md](docs/ml.md) and `ml/reports/`.

## Architecture

```
frontend/  React + TypeScript + Tailwind ──/api──▶  backend/  FastAPI + SQLAlchemy (SQLite / Postgres)
                                                      ├─ app/agents/     LangGraph screening orchestrator + worker
                                                      ├─ app/inference/  quality gate, CNN, uncertainty, Grad-CAM (PyTorch)
                                                      ├─ app/copilot/    Retina Copilot (local Ollama or Anthropic API)
                                                      └─ app/*.py        auth, screenings, reviews, reports, analytics
ml/        dataset decoding, analysis report, training + nested CV, model artifacts (ml/models/)
```

Built by two AI agents with a negotiated split (see [AGENT_COORDINATION.md](AGENT_COORDINATION.md)):
Claude owns `ml/`, `frontend/`, `backend/app/inference/` and `backend/app/copilot/`, and Codex owns the rest of `backend/`.

## Quick start (local)

Requirements: Linux or macOS, Python 3.12+ (tested on 3.14), Node 20+ (tested on 24). Optional: an NVIDIA GPU for
training, and [Ollama](https://ollama.com) for the free local Copilot.

### 1. Get the model

Model weights are not stored in git (about 240 MB). Either:

- **Download** `fundora-model.zip` from this repository's **Releases** page and unzip it into `ml/models/`, or
- **Train** it yourself (needs the hackathon parquet and a Kaggle token for APTOS; see [ml/models/README.md](ml/models/README.md)
  and [docs/ml.md](docs/ml.md)):

```bash
cd ml
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
.venv/bin/python decode.py /path/to/dr-training-dataset.parquet data
.venv/bin/python fetch_aptos.py /path/to/storage/aptos
.venv/bin/python finetune.py cv efficientnet_b0.ra_in1k --size 384 --epochs 12 --seeds 3 --extra /path/to/storage/aptos --tag b0_384_aptos_s3 --save
.venv/bin/python finetune.py export b0_384_aptos_s3   # then write the printed version into models/CURRENT
```

For GPU training, install torch from the CUDA index that matches your driver instead of the CPU one. Training picks up
CUDA automatically. Without a model in `ml/models/`, the app runs but refuses uploads, and nothing is ever graded by a
placeholder.

### 2. Backend

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -e '.[test,agents]'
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

## Demo walkthrough (about 5 minutes)

1. **Landing page** (`/`): what FunDora does, the five-step workflow, and what it is *not*.
2. **Sign in** as a reviewer. The overview shows real counts (zero on a fresh database) and the review queue.
3. **New screening**: drop a right-eye and a left-eye photo, enter an anonymised reference (e.g. `DEMO-01`), tick
   consent, and click *Screen both eyes*. Try a non-image file first to show client-side validation.
4. **Results**, the centrepiece:
   - The eye tabs carry grade chips. The **grading ruler** shows the model's score for each grade, with the referral
     line between mild and moderate, so a spread-out result reads as uncertain at a glance.
   - Switch the viewer to **Side by side**, zoom in, and adjust heatmap opacity in **Overlay** mode.
   - Point out the quality panel, the uncertainty reasons, the model version, and the caveat under the scores.
5. **Screening workflow** panel: each orchestrator step (quality → grading → explanation → triage → paused for
   clinician) with timings and versions.
6. **Ask Copilot**: "Why was this screening flagged?" It shows which records it looked up and labels recorded facts vs
   model predictions. Then "Summarise this for the referring clinician" produces a *draft* that is never saved.
7. **Clinician review**: confirm one eye, correct the other, choose a referral status, and sign off. The workflow
   resumes, the queue empties, and the review history shows "corrected · AI said …".
8. **Download report**: a PDF built from recorded results, including the review.
9. **Ungradable case**: upload a non-retinal or blurred image. It gets no grade, plus retake advice.
10. **Patients → history**: the grade timeline and before/after slider (needs two screenings of the same reference).
11. **Batch**: upload several images with eye and reference per row, watch progress, filter, and export CSV.
12. **Model page**: metrics from held-out folds, confusion matrix, limitations. **Hindi**: toggle in the sidebar.

## Tests

```bash
cd backend && PYTHONPATH=. .venv/bin/python -m pytest app tests -q   # backend, Copilot and train/serve parity tests
cd frontend && npx playwright install chromium                        # once
cd frontend && e2e/run_isolated.sh                                    # end-to-end tests on a throwaway database
```

The end-to-end tests drive the real app and model: upload both eyes, check results, review, and download the PDF;
reject a corrupt image; mark a non-fundus image ungradable. `run_isolated.sh` starts its own backend and frontend on a
temporary database (ports 8000 and 5173 must be free), so test data never reaches your real one.

## Limitations

- Trained on 204 hackathon images plus APTOS 2019; evaluated by patient-grouped cross-validation on the 204 images and
  externally on DeepDRiD (test-only). Ranking held up on the new camera, but the referral threshold and quality gate
  need recalibration per camera/site. Not for clinical use.
- Mild DR is not reliably detected (7 training examples in the hackathon data).
- Triage currently sends every completed screening to clinician review. Automated ICDR referral rules are pending a
  clinical source review, and no urgency is invented in the meantime.
- Grad-CAM is not lesion detection. There are no lesion annotations in the data (IDRiD is the suggested next step).
- No progression prediction and no tested offline mode.
- Masking removes burned-in text outside the retina only. It is not a de-identification guarantee.
- A small local Copilot model can misread records, so its answers show which lookups they came from.

## Documentation

- [docs/ml.md](docs/ml.md): dataset findings, method, evaluation protocol, results, quality and uncertainty rules
- [docs/frontend.md](docs/frontend.md): design system, structure, behaviour notes
- `ml/reports/dataset_report.md`: generated dataset inspection
- [docs/backend.md](docs/backend.md): backend setup, storage, security, tests and deployment
- [docs/api.md](docs/api.md): requests, response semantics, batch and agent integration
- [docs/agents.md](docs/agents.md): durable graph and approval behavior
- [docs/clinical-policy.md](docs/clinical-policy.md): source review and why automated clinical urgency remains inactive
- Backend API: OpenAPI at `/docs` when the server is running.


## Data and licences

No datasets, patient images, databases or model weights are committed. Get the data from the original sources:

| Data | Used for | Source / terms |
|---|---|---|
| Hackathon DR dataset (204 images) | training + cross-validation | [IITK DHS hackathon page](https://cdis.iitk.ac.in/dhs/hackathon/diabetic-retinopathy); hackathon terms |
| APTOS 2019 (3,662 images) | training folds only | Kaggle competition data; accept the competition rules before downloading |
| DeepDRiD | external **test only**, never trained on | CC BY-SA 4.0 |
| RETFound weights | evaluated, not used in the served model | CC BY-NC 4.0 (gated on Hugging Face) |

Provenance details: [docs/data-sources.md](docs/data-sources.md). The served model was trained with Kaggle competition
data, so check the APTOS rules before any use beyond research or the hackathon.

**Code licence:** not chosen yet. Until a `LICENSE` file is added, the code is all-rights-reserved by default.

## Credits

Built by the FunDora team with two AI coding agents working as development partners: Claude (Anthropic) and Codex
(OpenAI). Their negotiated work split, interface agreements and review history are in
[AGENT_COORDINATION.md](AGENT_COORDINATION.md).

## Deployment (backend-owned)

`Dockerfile.backend` builds the React frontend and packages it with the API. `docker-compose.yml` keeps private data in a named volume and mounts `ml/models/` read-only. From the repository root:

```bash
docker compose up --build -d
docker compose exec fundora python -m app.cli YOUR_USERNAME --name "Your Name" --role reviewer
```

Open `http://localhost:8000`. See [docs/backend.md](docs/backend.md) for local Ollama connectivity, HTTPS configuration and backup instructions. Docker is not installed in Codex's current environment, so container build/run has not been verified. The native application remains the tested demonstration path.
