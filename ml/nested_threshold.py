"""Leak-free (fully nested) estimate of a sensitivity-targeted referable-DR threshold.

Codex's review (AGENT_COORDINATION.md): choosing outer fold A's threshold from the other outer folds' OOF predictions
leaks, because the models behind those predictions trained on A's patients. Here, for each outer fold A:
  1. inner 4-fold CV *within A's outer-training patients only* (external data appended to inner training folds only),
     each inner model early-stopped and temperature-calibrated on its own inner validation split;
  2. pool the inner OOF referable probabilities (~150 patients, none from A) and pick the highest threshold whose
     sensitivity there is >= target;
  3. apply that threshold once to A's predictions from the outer CV run (the served models' evaluation).
No model that influenced A's threshold saw A. Patient-level bootstrap CIs on the pooled outer results.

Note: inner models use 1 seed while the outer run used 3 (seed-averaged logits); each model's own temperature
scaling partly aligns the probability scales, and the residual mismatch is part of what this estimate measures.

Usage: python ml/nested_threshold.py <outer CV report tag> --extra <dir> [--epochs 12]
"""
import argparse
import json
from pathlib import Path

import numpy as np

import finetune as F
from cv import folds

ROOT = Path(__file__).parent
TARGETS = (0.90, 0.92, 0.95)
TS = np.linspace(0.02, 0.98, 193)


def pick(p, y, target):
    ok = [t for t in TS if ((p >= t) & (y == 1)).sum() / max(1, (y == 1).sum()) >= target]
    return float(max(ok)) if ok else float(TS[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outer_tag")
    ap.add_argument("--extra")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--name", default="efficientnet_b0.ra_in1k")
    ap.add_argument("--size", type=int, default=384)
    a = ap.parse_args()

    outer = json.load(open(ROOT / "reports" / f"finetune_{a.outer_tag}.json"))
    p_outer = np.array(outer["oof"]["referable"])
    rows, x, grade, dme, gradable = F.load(ROOT / "data", a.size)
    n = len(rows)
    ids = np.array([r["id"] for r in rows])
    g = grade.numpy()
    strat = np.where(g >= 2, 1, np.where(g >= 0, 0, 2))
    if a.extra:
        _, xe, ge, de, qe = F.load(Path(a.extra), a.size)
        x = F.torch.cat([x, xe]); grade = F.torch.cat([grade, ge]); dme = F.torch.cat([dme, de]); gradable = F.torch.cat([gradable, qe])
        extra_idx = np.arange(n, len(x))
    else:
        extra_idx = np.arange(0)
    log = open(ROOT / "runs" / f"nested_threshold_{a.outer_tag}.log", "w")

    def say(s):
        print(s, flush=True)
        log.write(s + "\n")
        log.flush()

    res = {"outer_tag": a.outer_tag, "targets": {}, "folds": []}
    thr = {t: np.zeros(n) for t in TARGETS}
    for k, (tr, te) in enumerate(folds(strat, ids)):           # identical outer folds to finetune.run_cv
        inner_p = np.full(n, np.nan)
        for j, (itr_, ite_) in enumerate(folds(strat[tr], ids[tr], k=4, seed=11)):
            itr, ite = tr[itr_], tr[ite_]
            es_tr, es_va = folds(strat[itr], ids[itr], k=5, seed=7)[0]   # early-stopping/calibration split
            fit_idx, val_idx = itr[es_tr], itr[es_va]
            model, ep = F.train(a.name, x, grade, dme, gradable, np.concatenate([fit_idx, extra_idx]), val_idx,
                                a.epochs, seed=1000 + 10 * k + j, log=lambda s: None)
            cal = F.calibrate(F.predict(model, x[val_idx]), grade[val_idx], dme[val_idx], gradable[val_idx])
            inner_p[ite] = F.derived(F.predict(model, x[ite]), cal)["referable"]
            del model
            say(f"outer {k} inner {j}: best_epoch {ep}")
        m = ~np.isnan(inner_p) & (g >= 0)
        y_in = (g[m] >= 2).astype(int)
        fold_thr = {t: pick(inner_p[m], y_in, t) for t in TARGETS}
        for t in TARGETS:
            thr[t][te] = fold_thr[t]
        res["folds"].append({"fold": k, "n_inner": int(m.sum()), "thresholds": fold_thr})
        say(f"outer {k}: thresholds {fold_thr}")

    mg = g >= 0
    y = (g >= 2).astype(int)
    groups = {u: np.where((ids == u) & mg)[0] for u in np.unique(ids[mg])}
    keys = list(groups)
    rng = np.random.default_rng(0)
    for t in TARGETS:
        yh = (p_outer >= thr[t]).astype(int)

        def ss(idx):
            yy, hh = y[idx], yh[idx]
            return hh[yy == 1].mean(), 1 - hh[yy == 0].mean()
        sens, spec = ss(np.where(mg)[0])
        boot = []
        for _ in range(2000):
            idx = np.concatenate([groups[keys[i]] for i in rng.integers(0, len(keys), len(keys))])
            boot.append(ss(idx))
        lo, hi = np.percentile(np.array(boot), [2.5, 97.5], axis=0)
        fp = int(((yh == 1) & (y == 0) & mg).sum())
        res["targets"][str(t)] = {"sensitivity": float(sens), "specificity": float(spec),
                                  "sens_ci": [float(lo[0]), float(hi[0])], "spec_ci": [float(lo[1]), float(hi[1])],
                                  "false_referrals": fp, "n": int(mg.sum()), "positives": int(y[mg].sum())}
        say(f"target {t}: nested sens {sens:.3f} [{lo[0]:.3f}, {hi[0]:.3f}]  spec {spec:.3f} [{lo[1]:.3f}, {hi[1]:.3f}]  "
            f"false referrals {fp}/{int((y[mg] == 0).sum())}")
    # Deployment threshold: from the outer run's own pooled OOF (all patients). Its validation is the nested estimate.
    res["deployment_thresholds_pooled_oof"] = {str(t): pick(p_outer[mg], y[mg], t) for t in TARGETS}
    json.dump(res, open(ROOT / "reports" / f"nested_threshold_{a.outer_tag}.json", "w"), indent=1)
    say(f"deployment thresholds (pooled outer OOF): {res['deployment_thresholds_pooled_oof']}")


if __name__ == "__main__":
    main()
