# FunDora

[![CI](https://github.com/nishik2811-cell/fundora/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/nishik2811-cell/fundora/actions/workflows/ci.yml)

**AI-assisted diabetic retinopathy screening, from fundus photo to clinician sign-off.**

![FunDora landing page](docs/screenshots/landing.png)

FunDora checks each retinal photo's quality, grades diabetic retinopathy with a CNN ensemble, shows where the model
looked, and routes uncertain or referable cases to a clinician, who confirms or corrects the result. Every step is
recorded.

> Research prototype, not a medical device. A clinician makes every decision.

## Screenshots

| Results: grade, scores, Grad-CAM | Workflow and clinician review |
|---|---|
| ![Results page](docs/screenshots/results.png) | ![Workflow and review](docs/screenshots/workflow-review.png) |
| **Model page: validated metrics** | **Overview** |
| ![Model page](docs/screenshots/model.png) | ![Overview dashboard](docs/screenshots/dashboard.png) |

<sub>Fundus images in screenshots: DeepDRiD (CC BY-SA 4.0). Hackathon images are not redistributed.</sub>

## Features

- **Quality gate:** blurred, dark or non-retinal photos get no grade, just retake advice
- **Grading:** referable DR, 4-level severity and macular oedema from a 15-model EfficientNet-B0 ensemble
- **Explainability:** Grad-CAM heatmap with overlay, side-by-side, zoom and pan (model attention, not lesions)
- **Honest uncertainty:** borderline or unstable results are flagged and sent to review
- **Agentic workflow:** LangGraph pipeline (quality → grade → explain → triage → clinician approval → report), fully audited
- **Clinician review:** confirm or correct per eye; the AI's original output is never overwritten
- **Retina Copilot:** answers questions from real records, read-only, via local Ollama (free) or Claude
- **Also:** both-eye screening, batch upload with CSV export, patient history, analytics, PDF reports, English and Hindi

## Results

Patient-grouped cross-validation on the hackathon data (no patient in both training and test):

| | Value |
|---|---|
| Referable DR AUC | **0.93** |
| Sensitivity / specificity (threshold chosen per fold) | **83.9% / 75.5%** |
| Macular oedema AUC | 0.85 |

Tested on public datasets it never trained on, at the app's threshold (0.59):

| | Referable AUC | Sensitivity | Specificity |
|---|---|---|---|
| DeepDRiD (evaluation split) | **0.98** | 97% | 88% |
| IDRiD | **0.95** | 84% | 97% |
| Messidor-2 | **0.95** | 67% | 97% |

Known limits: a third of referable eyes were missed on Messidor-2, mild DR is unreliable, severe DR is often graded
moderate, and some poor-quality photos pass the quality gate. Full evaluation: [docs/ml.md](docs/ml.md).

## Quick start

```bash
# backend (Python 3.12+)
cd backend && python3 -m venv .venv
.venv/bin/pip install -c constraints.txt -e '.[test,agents]' -r ../ml/requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
mkdir -p data && .venv/bin/alembic upgrade head
.venv/bin/python -m app.cli admin --name "Admin" --role admin
DR_ORIGIN=http://localhost:5173 PYTHONPATH=. .venv/bin/uvicorn app.main:create_app --factory --port 8000

# frontend (Node 20+), in a second terminal
cd frontend && npm install && npx vite   # open http://localhost:5173
```

Model weights aren't in git: download `fundora-model.zip` from [Releases](https://github.com/nishik2811-cell/fundora/releases) and unzip it into
`ml/models/`. Full setup, public demo, configuration, tests and Docker: **[docs/setup.md](docs/setup.md)**.

## Stack

React · TypeScript · Tailwind · FastAPI · SQLAlchemy · LangGraph · PyTorch · timm · OpenCV · ReportLab

## Docs

[Setup](docs/setup.md) · [Demo walkthrough](docs/demo.md) · [Model and evaluation](docs/ml.md) ·
[Backend](docs/backend.md) · [API](docs/api.md) · [Agents](docs/agents.md) · [Data sources](docs/data-sources.md) ·
[Clinical policy](docs/clinical-policy.md) · [Frontend](docs/frontend.md)

## Data and licence

No datasets, patient images or model weights are in this repository. The model was trained on the hackathon data,
APTOS 2019 (Kaggle competition data) and [OIA-DDR](https://github.com/nkicsl/DDR-dataset)
([CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)), so the weights are for **non-commercial research
only**. It was tested on DeepDRiD, IDRiD and Messidor-2. See [docs/data-sources.md](docs/data-sources.md).
Code licence: not chosen yet (all rights reserved by default).
