"""Nested, patient-grouped cross-validation of linear heads on frozen embeddings.

Outer: 5-fold StratifiedGroupKFold by patient id -> reported metrics (outer predictions only).
Inner (inside each outer training fold): grouped CV predictions -> pick C, fit Platt calibration and
decision threshold. Nothing fitted on inner data ever sees the outer test fold.

Usage: python ml/cv.py ml/data <feature-file-stem> [...]   (e.g. efficientnet_b0.ra_in1k_384)
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, brier_score_loss, cohen_kappa_score, confusion_matrix, f1_score,
                             roc_auc_score)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).parent
SEED = 0
CS = [0.001, 0.003, 0.01, 0.03, 0.1]
GRADE5 = ["No DR", "Mild NPDR", "Moderate NPDR", "Severe NPDR", "PDR"]
GRADE4 = {"No DR": "no_dr", "Mild NPDR": "mild", "Moderate NPDR": "moderate", "Severe NPDR": "severe_pdr", "PDR": "severe_pdr"}
# Referable DR = moderate NPDR or worse (ICDR); this dataset has no DME-grade split, so DME is a separate head.
TARGETS = {
    "referable": (lambda r: r["dr_category"] in GRADE5, lambda r: int(r["dr_category"] in GRADE5[2:])),
    "any_dr": (lambda r: r["dr_category"] in GRADE5, lambda r: int(r["dr_category"] != "No DR")),
    "dme": (lambda r: r["macular_edema"] in ("Yes", "No"), lambda r: int(r["macular_edema"] == "Yes")),
    "gradable": (lambda r: True, lambda r: int(r["dr_category"] != "Ungradable")),
}


def head(c: float, multi: bool = False):
    return make_pipeline(StandardScaler(), LogisticRegression(C=c, class_weight="balanced", max_iter=5000))


def folds(y, g, k=5, seed=SEED):
    k = min(k, int(np.bincount(y).min())) if np.bincount(y).min() >= 2 else 2
    return list(StratifiedGroupKFold(n_splits=k, shuffle=True, random_state=seed).split(np.zeros(len(y)), y, g))


def inner_oof(X, y, g, c, multi=False, strat=None, n_classes=None):
    """Out-of-fold probabilities. Multiclass columns are indexed by class id, so a class absent
    from an inner training fold just gets probability 0 instead of shifting columns."""
    p = np.zeros((len(y), n_classes)) if multi else np.zeros(len(y))
    for tr, te in folds(y if strat is None else strat, g, k=4, seed=SEED + 1):
        m = head(c).fit(X[tr], y[tr])
        if multi:
            p[np.ix_(te, m.classes_)] = m.predict_proba(X[te])
        else:
            p[te] = m.predict_proba(X[te])[:, 1]
    return p


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def fit_binary(X, y, g, objective="f1"):
    """Choose C, Platt calibration and threshold using inner grouped CV on (X, y) only."""
    best = None
    for c in CS:
        p = inner_oof(X, y, g, c)
        score = roc_auc_score(y, p) if len(set(y)) > 1 else 0
        if best is None or score > best[0]:
            best = (score, c, p)
    _, c, p = best
    platt = LogisticRegression(C=1e6).fit(logit(p)[:, None], y)
    pc = platt.predict_proba(logit(p)[:, None])[:, 1]
    ts = np.linspace(0.05, 0.95, 91)
    if objective == "sens90":  # screening: highest threshold keeping sensitivity >= 0.90 on inner data
        ok = [t for t in ts if ((pc >= t) & (y == 1)).sum() / max(1, (y == 1).sum()) >= 0.90]
        thr = max(ok) if ok else 0.5
    else:
        thr = max(ts, key=lambda t: f1_score(y, pc >= t, zero_division=0))
    return {"C": c, "platt": platt, "threshold": float(thr), "model": head(c).fit(X, y)}


def predict_binary(fit, X):
    raw = fit["model"].predict_proba(X)[:, 1]
    return fit["platt"].predict_proba(logit(raw)[:, None])[:, 1]


def ece(y, p, bins=10):
    e, edges = 0.0, np.linspace(0, 1, bins + 1)
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi) if hi < 1 else (p >= lo)
        if m.any():
            e += m.mean() * abs(y[m].mean() - p[m].mean())
    return float(e)


def binary_metrics(y, p, thr):
    yh = (p >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, yh, labels=[0, 1]).ravel()
    return {
        "n": int(len(y)), "pos": int(y.sum()),
        "f1": f1_score(y, yh, zero_division=0), "macro_f1": f1_score(y, yh, average="macro", zero_division=0),
        "accuracy": accuracy_score(y, yh), "auc": roc_auc_score(y, p),
        "sensitivity": tp / max(1, tp + fn), "specificity": tn / max(1, tn + fp),
        "ppv": tp / max(1, tp + fp), "npv": tn / max(1, tn + fn),
        "brier": brier_score_loss(y, p), "ece": ece(y, p), "confusion": [[int(tn), int(fp)], [int(fn), int(tp)]],
    }


def run_binary(X, rows, name, objective):
    keep, lab = TARGETS[name]
    idx = np.array([i for i, r in enumerate(rows) if keep(r)])
    y = np.array([lab(rows[i]) for i in idx])
    g = np.array([rows[i]["id"] for i in idx])
    Xs = X[idx]
    p, thr_at = np.zeros(len(y)), np.zeros(len(y))
    chosen = []
    for tr, te in folds(y, g):
        f = fit_binary(Xs[tr], y[tr], g[tr], objective)
        p[te], thr_at[te] = predict_binary(f, Xs[te]), f["threshold"]
        chosen.append({"C": f["C"], "threshold": f["threshold"]})
    yh = (p >= thr_at).astype(int)
    m = binary_metrics(y, p, 0.5)  # threshold-free parts
    m.update({k: v for k, v in binary_metrics(y, yh.astype(float), 0.5).items() if k not in ("auc", "brier", "ece")})
    m["folds"] = chosen
    m["oof"] = {"row": idx.tolist(), "y": y.tolist(), "p": p.round(4).tolist(), "thr": thr_at.round(3).tolist()}
    return m


def run_grade(X, rows, mapping, labels):
    idx = np.array([i for i, r in enumerate(rows) if r["dr_category"] in GRADE5])
    names = [mapping[rows[i]["dr_category"]] for i in idx]
    y = np.array([labels.index(n) for n in names])
    g = np.array([rows[i]["id"] for i in idx])
    Xs = X[idx]
    pred = np.zeros(len(y), int)
    # Stratify on the referable split: rare grades can't fill 5 folds on their own.
    strat = (y >= 2).astype(int)  # labels are ordered; index 2 = moderate
    for tr, te in folds(strat, g):
        best = None
        for c in CS:
            pi = inner_oof(Xs[tr], y[tr], g[tr], c, multi=True, strat=strat[tr], n_classes=len(labels))
            s = f1_score(y[tr], pi.argmax(1), average="macro", zero_division=0)
            best = max(best or (s, c), (s, c))
        m = head(best[1]).fit(Xs[tr], y[tr])
        pred[te] = m.classes_[m.predict_proba(Xs[te]).argmax(1)]
    per = f1_score(y, pred, labels=range(len(labels)), average=None, zero_division=0)
    return {
        "labels": labels, "support": np.bincount(y, minlength=len(labels)).tolist(),
        "accuracy": accuracy_score(y, pred), "macro_f1": f1_score(y, pred, average="macro", zero_division=0),
        "weighted_f1": f1_score(y, pred, average="weighted", zero_division=0),
        "qwk": cohen_kappa_score(y, pred, weights="quadratic"),
        "per_class_f1": dict(zip(labels, per.round(3).tolist())),
        "confusion": confusion_matrix(y, pred, labels=range(len(labels))).tolist(),
    }


def main(data, stems):
    rows = list(csv.DictReader(open(Path(data) / "labels.csv")))
    out = ROOT / "reports"
    summary = []
    for stem in stems:
        X = np.load(ROOT / "runs" / "features" / f"{stem}.npy")
        res = {
            "features": stem,
            "referable": run_binary(X, rows, "referable", "sens90"),
            "any_dr": run_binary(X, rows, "any_dr", "f1"),
            "dme": run_binary(X, rows, "dme", "f1"),
            "gradable": run_binary(X, rows, "gradable", "f1"),
            "grade4": run_grade(X, rows, GRADE4, ["no_dr", "mild", "moderate", "severe_pdr"]),
            "grade5": run_grade(X, rows, {k: k for k in GRADE5}, GRADE5),
        }
        json.dump(res, open(out / f"cv_{stem}.json", "w"), indent=1, default=float)
        r = res
        summary.append(f"| {stem} | {r['referable']['auc']:.3f} | {r['referable']['f1']:.3f} | {r['referable']['sensitivity']:.2f}/{r['referable']['specificity']:.2f} "
                       f"| {r['any_dr']['auc']:.3f} | {r['dme']['auc']:.3f} | {r['dme']['f1']:.3f} | {r['gradable']['auc']:.3f} "
                       f"| {r['grade4']['weighted_f1']:.3f} | {r['grade4']['macro_f1']:.3f} | {r['grade4']['qwk']:.3f} |")
        print(summary[-1], flush=True)
    hdr = ("| Features | Ref AUC | Ref F1 | Ref sens/spec | AnyDR AUC | DME AUC | DME F1 | Gradable AUC | Grade4 wF1 | Grade4 mF1 | Grade4 QWK |\n"
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    (out / "cv_summary.md").write_text(hdr + "\n" + "\n".join(summary) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
