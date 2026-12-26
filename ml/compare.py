"""Patient-level paired bootstrap of two CV runs' outer-fold predictions (same patients, same folds), or of two models'
external_eval.py reports on the same images. For external reports each model is also shown at a cut-off (default: its own).

Usage: python ml/compare.py reports/finetune_A.json reports/finetune_B.json   (reports B minus A)
       python ml/compare.py reports/external_X.json reports/external_X_<version>.json [cut-off A] [cut-off B]
       python ml/compare.py severe A1.json[,A2.json] B1.json[,B2.json]  [the same for the next dataset ...]
Severe-vs-moderate AUC (severe or proliferative against moderate photos, by p(severe)) for each dataset and as the plain average
over datasets, patients resampled within each dataset. Splits of one dataset are joined with commas.
A path may also be "one.json+two.json": the plain average of two models, which is what serving both ensembles together gives.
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


def load(path):
    """A report, or the average of two reports on the same images written as 'a.json+b.json'."""
    a, *more = (json.load(open(p)) for p in str(path).split("+"))
    for b in more:
        if "oof" in a:
            a["oof"] = {k: ((np.array(a["oof"][k]) + np.array(b["oof"][k])) / 2).tolist() for k in ("referable", "grade_probs", "dme", "gradable")}
            continue
        a["model_version"] += " + " + b["model_version"]
        for x, y in zip(a["per_image"], b["per_image"], strict=True):
            if x["image"] != y["image"]:
                raise SystemExit("the two reports are not on the same images")
            x["probs"] = ((np.array(x["probs"]) + np.array(y["probs"])) / 2).tolist()
            x["gradable"] = None  # needs the combination's own quality cut-off
    return a


def main(a_path, b_path, n_boot=2000):
    rows = list(csv.DictReader(open(ROOT / "data" / "labels.csv")))
    A, B = (load(p)["oof"] for p in (a_path, b_path))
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


def external(a_path, b_path, thr_a=None, thr_b=None, n_boot=2000):
    A, B = load(a_path), load(b_path)
    ra, rb = ([r for r in d["per_image"] if r["grade5"] >= 0] for d in (A, B))
    if [(r["image"], r["grade5"]) for r in ra] != [(r["image"], r["grade5"]) for r in rb]:
        raise SystemExit("the two reports are not on the same images")
    y5 = np.array([r["grade5"] for r in ra])
    pats = np.array([r["patient"] for r in ra])
    groups = [np.flatnonzero(pats == u) for u in np.unique(pats)]
    rng = np.random.default_rng(0)
    boots = [np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))]) for _ in range(n_boot)]
    print(f"{A['dataset']}: {len(ra)} graded images\n  A = {A['model_version']}\n  B = {B['model_version']}")
    ref, dr = (lambda rs: np.array([r["probs"][2] + r["probs"][3] for r in rs])), (lambda rs: np.array([1 - r["probs"][0] for r in rs]))
    for label, y, f in (("referable AUC", y5 >= 2, ref), ("any-DR AUC", y5 >= 1, dr)):
        a, b = f(ra), f(rb)
        d = [roc_auc_score(y[s], b[s]) - roc_auc_score(y[s], a[s]) for s in boots if 0 < y[s].sum() < len(s)]
        lo, hi = np.percentile(d, [2.5, 97.5])
        verdict = "B better" if lo > 0 else "B worse" if hi < 0 else "no significant difference"
        print(f"  {label:14s} A {roc_auc_score(y, a):.3f}  B {roc_auc_score(y, b):.3f}  95% CI of B-A [{lo:+.3f}, {hi:+.3f}]  {verdict}")
    y4, ga, gb = np.minimum(y5, 3), *(np.array([r["probs"] for r in rs]).argmax(1) for rs in (ra, rb))
    qwk = lambda s, g: cohen_kappa_score(y4[s], g[s], weights="quadratic")  # noqa: E731
    lo, hi = np.percentile([qwk(s, gb) - qwk(s, ga) for s in boots], [2.5, 97.5])
    every = np.arange(len(y4))
    print(f"  grade QWK      A {qwk(every, ga):.3f}  B {qwk(every, gb):.3f}  95% CI of B-A [{lo:+.3f}, {hi:+.3f}]  "
          + ("B better" if lo > 0 else "B worse" if hi < 0 else "no significant difference"))
    y = y5 >= 2
    for name, d, rs, t in (("A", A, ra, thr_a), ("B", B, rb, thr_b)):
        t = float(t or d["threshold_referable"])
        flag, ok = ref(rs) >= t, np.array([bool(r["gradable"]) for r in rs])
        for what, m in (("all", np.ones(len(rs), bool)), *([("quality-accepted", ok)] if ok.any() else [])):
            print(f"  {name} at {t:.2f}, {what} ({m.sum()}): sensitivity {flag[m & y].mean():.3f}, specificity {(~flag[m & ~y]).mean():.3f}")


def severe(*paths, n_boot=2000):
    rng, diffs, means = np.random.default_rng(0), [], []
    verdict = lambda d: (lambda lo, hi: f"95% CI of B-A [{lo:+.3f}, {hi:+.3f}]  " + (  # noqa: E731
        "B better" if lo > 0 else "B worse" if hi < 0 else "no significant difference"))(*np.percentile(d, [2.5, 97.5]))
    for a_paths, b_paths in zip(paths[::2], paths[1::2], strict=True):
        ra, rb = ([{**r, "patient": (i, r["patient"])} for i, p in enumerate(ps.split(",")) for r in load(p)["per_image"]
                   if r["grade5"] >= 2] for ps in (a_paths, b_paths))
        if [(r["image"], r["grade5"]) for r in ra] != [(r["image"], r["grade5"]) for r in rb]:
            raise SystemExit("the two reports are not on the same images")
        y = np.array([r["grade5"] >= 3 for r in ra])
        a, b = (np.array([r["probs"][3] for r in rs]) for rs in (ra, rb))
        by = {}
        for i, r in enumerate(ra):
            by.setdefault(r["patient"], []).append(i)
        groups, d = [np.array(g) for g in by.values()], []
        while len(d) < n_boot:
            s = np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))])
            if 0 < y[s].sum() < len(s):
                d.append(roc_auc_score(y[s], b[s]) - roc_auc_score(y[s], a[s]))
        diffs.append(d)
        means.append((roc_auc_score(y, a), roc_auc_score(y, b)))
        print(f"  {Path(a_paths.split(',')[0]).stem[:40]:40s} {y.sum()} severe, {(~y).sum()} moderate: A {means[-1][0]:.3f}  B {means[-1][1]:.3f}  {verdict(d)}")
    a, b = np.mean(means, 0)
    print(f"  {'average of the datasets':40s} A {a:.3f}  B {b:.3f}  {verdict(np.mean(diffs, 0))}")


if __name__ == "__main__":
    if sys.argv[1] == "severe":
        sys.exit(severe(*sys.argv[2:]))
    (external if "external_" in Path(sys.argv[1]).name else main)(*sys.argv[1:])
