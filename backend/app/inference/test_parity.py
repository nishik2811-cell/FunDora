"""Train/serve parity: the served ensemble must produce the same probabilities as the cross-validation evaluation
pipeline (ml/finetune.py: load -> to_input -> predict with flip TTA -> seed-mean logits per fold -> fold temperatures ->
mean across folds). Run: cd backend && PYTHONPATH=. .venv/bin/python -m pytest app/inference/test_parity.py -q
Skips when no ensemble artifact or decoded training images are present.
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

ROOT = Path(__file__).resolve().parents[3]
ML = ROOT / "ml"


def _served():
    d = Path(os.environ.get("DR_MODEL_DIR", ML / "models"))
    v = (d / "CURRENT").read_text().strip() if (d / "CURRENT").exists() else ""
    return d / v if (d / v / "meta.json").exists() else None


@pytest.mark.skipif(_served() is None or not (ML / "data" / "labels.csv").exists(), reason="needs ensemble + data")
def test_served_matches_training_pipeline():
    sys.path.insert(0, str(ML))
    spec = importlib.util.spec_from_file_location("ft", ML / "finetune.py")
    ft = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ft)
    ft.DEVICE = "cpu"  # fp32 on both sides
    import app.inference as inf

    art = _served()
    meta = json.loads((art / "meta.json").read_text())
    rows, x, *_ = ft.load(ML / "data", meta["input_size"])
    idx = [0, 1, 7, 50, 120]
    folds: dict = {}
    for m in meta["members"]:
        net = ft.Net(meta["backbone"], pretrained=False)
        net.load_state_dict(torch.load(art / m["file"], map_location="cpu", weights_only=True))
        lg, ld, lq = ft.predict(net.eval(), x[idx])
        folds.setdefault(m["fold"], {"cal": m["calibration"], "out": []})["out"].append((lg, ld, lq))
    reference = []
    for f in folds.values():
        reference.append(ft.derived(ft.mean_out(f["out"]), f["cal"]))

    from PIL import Image
    for j, i in enumerate(idx):
        rgb = np.asarray(Image.open(ML / "data" / "images" / rows[i]["file"]).convert("RGB"))
        p, _, _ = inf._forward(rgb)
        for served_key, validation_key in (("grade", "grade_probs"), ("dme", "dme"), ("gradable", "gradable")):
            expected = np.mean([fold[validation_key][j] for fold in reference], axis=0)
            np.testing.assert_allclose(p[served_key].mean(0), expected, atol=2e-3, err_msg=f"{served_key} on sample {i}")
