# Model artifacts (not in git)

Trained weights are too large for the repository. The app loads the version named in `ml/models/CURRENT`
(override with `DR_MODEL_DIR` / `DR_MODEL_VERSION`).

**Get the served model:** download `fundora-model.zip` from the repository's GitHub Releases page and unzip it here,
so that this folder contains `CURRENT` and the `efficientnet_b0-384-ens15-…` directory.

**Or train it yourself** (see `docs/ml.md`):

```bash
cd ml
.venv/bin/python decode.py /path/to/dr-training-dataset.parquet data
.venv/bin/python fetch_aptos.py /path/to/storage/aptos        # needs a Kaggle token
.venv/bin/python finetune.py cv efficientnet_b0.ra_in1k --size 384 --epochs 12 --seeds 3 --extra /path/to/storage/aptos --tag b0_384_aptos_s3 --save
.venv/bin/python finetune.py export b0_384_aptos_s3
```

Without a model the app still runs, but refuses uploads. Nothing is ever graded by a placeholder.
