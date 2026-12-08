"""Patient-level paired bootstrap of two CV runs' outer-fold predictions (same patients, same folds).

Usage: python ml/compare.py reports/finetune_A.json reports/finetune_B.json   (reports B minus A)
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.metrics import cohen_kappa_score, roc_auc_score

ROOT = Path(__file__).parent
G5 = ["No DR", "Mild NPDR", "Moderate NPDR", "Severe NPDR", "PDR"]
G4 = {"No DR": 0, "Mild NPDR": 1, "Moderate NPDR": 2, "Severe NPDR": 3, "PDR": 3}


def main(a_path, b_path, n_boot=2000):
    rows = list(csv.DictReader(open(ROOT / "data" / "labels.csv")))
    A, B = (json.load(open(p))["oof"] for p in (a_path, b_path))
    rng = np.random.default_rng(0)
    tasks = {
        "referable AUC": ("referable", lambda r: int(r["dr_category"] in G5[2:]), lambda r: r["dr_category"] in G5, "auc"),
        "DME AUC": ("dme", lambda r: int(r["macular_edema"] == "Yes"), lambda r: r["macular_edema"] in ("Yes", "No"), "auc"),
        "ungradable AUC": ("gradable", lambda r: int(r["dr_category"] == "Ungradable"), lambda r: True, "auc_inv"),
        "grade QWK": ("grade_probs", lambda r: G4[r["dr_category"]], lambda r: r["dr_category"] in G5, "qwk"),
    }
    print(f"B = {Path(b_path).stem}  vs  A = {Path(a_path).stem}")
    for label, (key, lab, keep, kind) in tasks.items():
        idx = np.array([i for i, r in enumerate(rows) if keep(r)])
        y = np.array([lab(rows[i]) for i in idx])
        a, b = np.array(A[key])[idx], np.array(B[key])[idx]
        if kind == "auc_inv":
            a, b = 1 - a, 1 - b
        score = (lambda yy, pp: roc_auc_score(yy, pp)) if kind != "qwk" else \
            (lambda yy, pp: cohen_kappa_score(yy, pp.argmax(1), weights="quadratic"))
        ids = np.array([rows[i]["id"] for i in idx])
        groups = [np.where(ids == u)[0] for u in np.unique(ids)]
        d = []
        for _ in range(n_boot):
            s = np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))])
            if len(set(y[s])) < 2:
                continue
            d.append(score(y[s], b[s]) - score(y[s], a[s]))
        d = np.array(d)
        lo, hi = np.percentile(d, [2.5, 97.5])
        verdict = "B better" if lo > 0 else "B worse" if hi < 0 else "no significant difference"
        print(f"  {label:15s} A {score(y, a):.3f}  B {score(y, b):.3f}  diff {d.mean():+.3f}  95% CI [{lo:+.3f}, {hi:+.3f}]  {verdict}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
