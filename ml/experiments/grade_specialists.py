"""Evaluate two within-severity-group heads on the original patient folds.

Run with ml/.venv/bin/python ml/experiments/grade_specialists.py. The backbone
for the 512px cache is frozen ImageNet EfficientNet, independent of these folds.
The two heads only redistribute the parent CNN's mass *within* each grade pair.
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cv import GRADE4, folds, head

GRADES = ["no_dr", "mild", "moderate", "severe_pdr"]


def score(y, pred):
    cm = confusion_matrix(y, pred, labels=range(4))
    return {
        "confusion": cm.tolist(),
        "accuracy": accuracy_score(y, pred),
        "macro_f1": f1_score(y, pred, average="macro", labels=range(4), zero_division=0),
        "qwk": cohen_kappa_score(y, pred, labels=range(4), weights="quadratic"),
        "recall": dict(zip(GRADES, (cm.diagonal() / cm.sum(axis=1)).tolist())),
    }


def macro_f1(cm):
    totals = cm.sum(axis=0) + cm.sum(axis=1)
    return np.divide(2 * cm.diagonal(), totals, out=np.zeros(4), where=totals > 0).mean()


def compare_patients(y, original, candidate, ids):
    # Resample whole patients, keeping both model predictions paired in each draw.
    groups = [np.flatnonzero(ids == group) for group in np.unique(ids)]
    matrices = np.array([[confusion_matrix(y[ix], pred[ix], labels=range(4))
                          for pred in (original, candidate)] for ix in groups])
    rng = np.random.default_rng(42)
    differences = []
    for _ in range(2000):
        a, b = matrices[rng.integers(len(groups), size=len(groups))].sum(axis=0)
        differences.append(macro_f1(b) - macro_f1(a))
    return np.percentile(differences, [2.5, 97.5]).tolist()


def main():
    labels = ROOT / "data/labels.csv"
    features = ROOT / "runs/features/efficientnet_b0.ra_in1k_512.npy"
    reference = ROOT / "reports/finetune_b0_384_aptos_s3.json"
    with labels.open() as source:
        rows = list(csv.DictReader(source))
    archive = json.loads(reference.read_text())
    assert archive["grade4"]["labels"] == GRADES
    original = np.asarray(archive["oof"]["grade_probs"])
    X = np.load(features)
    assert len(rows) == len(X) == len(original)
    y = np.array([GRADES.index(GRADE4[r["dr_category"]]) if r["dr_category"] in GRADE4 else -1 for r in rows])
    ids = np.array([r["id"] for r in rows])
    strat = np.where(y >= 2, 1, np.where(y >= 0, 0, 2))
    candidate = np.full_like(original, np.nan)
    coverage = np.zeros(len(rows), dtype=int)
    for train, test in folds(strat, ids):
        assert not set(ids[train]).intersection(ids[test])
        coverage[test] += 1
        for low in (0, 2):
            fit = train[np.isin(y[train], [low, low + 1])]
            assert len(np.unique(y[fit])) == 2
            model = head(0.01).fit(X[fit], y[fit] == low + 1)
            conditional = model.predict_proba(X[test])[:, 1]
            mass = original[test, low:low + 2].sum(axis=1)
            high = (original[test, low + 1] + mass * conditional) / 2
            candidate[test, low + 1] = high
            candidate[test, low] = mass - high
    assert (coverage == 1).all() and np.isfinite(candidate).all()
    assert np.allclose(original[:, 2:].sum(axis=1), candidate[:, 2:].sum(axis=1))
    use = y >= 0
    baseline, proposed = (p[use].argmax(1) for p in (original, candidate))
    current = score(y[use], baseline)
    assert current["confusion"] == archive["grade4"]["confusion"]
    report = {
        "source_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (labels, features, reference)},
        "graded_images": int(use.sum()), "graded_patients": len(np.unique(ids[use])),
        "grade_order": GRADES, "baseline": current, "candidate": score(y[use], proposed),
        "macro_f1_difference_ci95": compare_patients(y[use], baseline, proposed, ids[use]),
    }
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
