"""One-shot evaluation on the hackathon sample testing set. TEST DATA ONLY: never used for training or for choosing
between models. Every run is appended to reports/test_runs.log; re-running on the same file needs --force and is
recorded as such, so peeking is visible.

Evaluates exactly what the app serves: the backend inference adapter (quality gate + model + thresholds).

Usage (backend venv, so the adapter's dependencies are present):
  cd backend && PYTHONPATH=. .venv/bin/python ../ml/evaluate_test.py /path/to/test.parquet [--version <model version>] [--force]
"""
import argparse
import csv
import hashlib
import io
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from PIL import Image

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from cv import GRADE4, GRADE5, binary_metrics  # noqa: E402
from decode import decode_vector  # noqa: E402

GRADES = ["no_dr", "mild", "moderate", "severe_pdr"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("parquet")
    ap.add_argument("--version", help="model version to evaluate (default: models/CURRENT)")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    if a.version:
        os.environ["DR_MODEL_VERSION"] = a.version
    import app.inference as inf  # noqa: E402  (backend package; run with PYTHONPATH=backend)
    info = inf.model_info()
    if not info["ready"]:
        raise SystemExit(f"model not ready: {info.get('reason')}")
    version = info["version"]

    data = Path(a.parquet).read_bytes()
    file_hash = hashlib.sha256(data).hexdigest()[:12]
    out = ROOT / "reports" / f"test_{file_hash}_{version}.json"
    log = ROOT / "reports" / "test_runs.log"
    if out.exists() and not a.force:
        raise SystemExit(f"{out.name} exists: this model was already evaluated on this test file. Use --force to re-run (logged).")
    with open(log, "a") as f:
        f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} file={Path(a.parquet).name} sha={file_hash} model={version}"
                f"{' FORCED' if out.exists() else ''}\n")

    rows = pq.read_table(io.BytesIO(data)).to_pylist()
    has_labels = "dr_category" in rows[0]
    preds = []
    for i, r in enumerate(rows):
        try:
            buf = io.BytesIO()
            Image.fromarray(decode_vector(r["image_vector"])).save(buf, format="PNG")
            res = inf.analyze(inf.sanitize_image(buf.getvalue()), with_cam=False)
            preds.append({"row": i, "id": r.get("id"), "label": r.get("dr_category"), "dme_label": r.get("macular_edema"),
                          "gradable": res.quality.gradable, "issues": "|".join(res.quality.issues), "grade": res.grade,
                          "referable_prob": res.referable_prob, "referable": res.referable_dr, "dme_prob": res.dme_prob,
                          "uncertainty": res.uncertainty, "needs_review": res.needs_review, "error": ""})
        except Exception as e:
            preds.append({"row": i, "id": r.get("id"), "label": r.get("dr_category"), "error": f"{type(e).__name__}: {e}"})

    with open(out.with_suffix(".csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=sorted({k for p in preds for k in p}))
        w.writeheader()
        w.writerows(preds)

    res = {"model": version, "test_file": Path(a.parquet).name, "test_sha": file_hash, "n": len(rows),
           "has_labels": has_labels, "errors": sum(bool(p.get("error")) for p in preds)}
    if has_labels:
        ok = [p for p in preds if not p.get("error")]
        res["ungradable_flagged"] = sum(not p["gradable"] for p in ok)
        res["label_ungradable"] = sum(p["label"] == "Ungradable" for p in ok)
        g = [p for p in ok if p["gradable"] and p["label"] in GRADE5]
        res["graded_by_model"] = len(g)
        if g:
            y = np.array([int(p["label"] in GRADE5[2:]) for p in g])
            pr = np.array([p["referable_prob"] for p in g])
            thr = info["thresholds"]["referable"]
            if len(set(y)) > 1:
                m = binary_metrics(y, pr, 0.5)
                m.update({k: v for k, v in binary_metrics(y, (pr >= thr).astype(float), 0.5).items() if k not in ("auc", "brier", "ece")})
                res["referable"] = m
            from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, f1_score
            yt = np.array([GRADES.index(GRADE4[p["label"]]) for p in g])
            yp = np.array([GRADES.index(p["grade"]) for p in g])
            res["grade4"] = {"accuracy": accuracy_score(yt, yp), "weighted_f1": f1_score(yt, yp, average="weighted", zero_division=0),
                             "macro_f1": f1_score(yt, yp, average="macro", zero_division=0),
                             "qwk": cohen_kappa_score(yt, yp, weights="quadratic") if len(set(yt)) > 1 else None,
                             "confusion": confusion_matrix(yt, yp, labels=range(4)).tolist(),
                             "support": np.bincount(yt, minlength=4).tolist()}
        d = [p for p in ok if p["gradable"] and p.get("dme_label") in ("Yes", "No")]
        if d and len({p["dme_label"] for p in d}) > 1:
            res["dme"] = binary_metrics(np.array([int(p["dme_label"] == "Yes") for p in d]), np.array([p["dme_prob"] for p in d]), 0.5)
    json.dump(res, open(out, "w"), indent=1, default=float)
    print(json.dumps({k: v for k, v in res.items() if k not in ("referable", "grade4", "dme")}, default=float))
    for k in ("referable", "grade4", "dme"):
        if k in res:
            print(k, {kk: round(vv, 3) for kk, vv in res[k].items() if isinstance(vv, float)})
    print("saved", out.name, "+ per-image CSV")


if __name__ == "__main__":
    main()
