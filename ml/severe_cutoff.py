"""Choose a cut-off for the "severe" grade and show what it changes on external_eval.py reports.

The grade is normally the most likely of the four. With the cut-off, a photo already flagged as referable is also graded
severe when p(severe) reaches it. The cut-off is the highest at which >= 80% of the severe or proliferative photos in the
tuning reports are graded severe, every tuning set counting equally. Tuning sets are the *_cal parts written by holdout.py
and split_paraguay.py that the model was not trained on; never a test set.

Usage: python ml/severe_cutoff.py <tuning report>[,<tuning report> ...] <test report> [...]   (all from the same model)
"""
import json
import sys

import numpy as np
from sklearn.metrics import cohen_kappa_score, roc_auc_score

RECALL = 0.80


def load(path):
    d = json.load(open(path))
    r = [x for x in d["per_image"] if x["grade5"] >= 0]
    return d, np.array([x["probs"] for x in r]), np.array([x["grade5"] for x in r]), np.array([x["patient"] for x in r])


def grades(P, thr_ref, cut=None):
    g = P.argmax(1)
    if cut is not None:
        g[(P[:, 3] >= cut) & (P[:, 2] + P[:, 3] >= thr_ref)] = 3
    return g


def choose(sets, thr_ref):
    recall = lambda t: np.mean([(grades(P[y >= 3], thr_ref, t) == 3).mean() for P, y in sets])  # noqa: E731
    ok = [t for t in np.arange(0.01, 0.991, 0.01) if recall(t) >= RECALL]
    if not ok:
        raise SystemExit("no cut-off reaches the target: too many severe photos are not flagged as referable")
    return round(float(max(ok)), 2)


def main(tuning, *tests):
    tuning = tuning.split(",")
    d = load(tuning[0])[0]
    version, thr = d["model_version"], d["threshold_referable"]
    cut = choose([load(t)[1:3] for t in tuning], thr)
    print(f"{version}\nsevere cut-off {cut} from {len(tuning)} tuning set(s)")
    rng = np.random.default_rng(0)
    for path in (*tuning, *tests):
        d, P, y, pat = load(path)
        assert d["model_version"] == version
        y4, old, new = np.minimum(y, 3), grades(P, thr), grades(P, thr, cut)
        qwk = lambda s, g: cohen_kappa_score(y4[s], g[s], weights="quadratic")  # noqa: E731
        groups = [np.flatnonzero(pat == u) for u in np.unique(pat)]
        diff = []
        for _ in range(500):
            s = np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))])
            diff.append(qwk(s, new) - qwk(s, old))
        lo, hi = np.percentile(diff, [2.5, 97.5])
        every, ref = np.arange(len(y)), y >= 2
        print(f"\n{d['dataset']}: severe vs moderate AUC {roc_auc_score(y[ref] >= 3, P[ref, 3]):.3f}")
        for name, g in (("most likely", old), ("cut-off", new)):
            n = lambda m: f"{(g[m] == 3).sum()}/{m.sum()} ({(g[m] == 3).mean():.0%})"  # noqa: E731
            print(f"  {name:11s} graded severe: severe NPDR {n(y == 3)}, PDR {n(y == 4)}, moderate {n(y == 2)}, "
                  f"milder {n(y < 2)}; QWK {qwk(every, g):.3f}")
        print(f"  QWK change 95% CI [{lo:+.3f}, {hi:+.3f}]")


if __name__ == "__main__":
    p = np.array([[0, .1, .5, .4], [0, .7, 0, .3], [0, 0, .2, .8], [.9, .1, 0, 0]])  # self-check
    assert grades(p, .5, .3).tolist() == [3, 1, 3, 0] and grades(p, .5).tolist() == [2, 1, 3, 0]
    main(*sys.argv[1:])
