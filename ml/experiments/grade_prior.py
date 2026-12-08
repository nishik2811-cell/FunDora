"""Choose the strength of grade-prior adjustment within each fold, then score held-out patients.

OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1 ml/.venv/bin/python ml/experiments/grade_prior.py
"""
import json

import numpy as np

from grade_specialists import GRADES, ROOT, compare_patients, score
from cv import folds
import finetune as F
from sklearn.metrics import f1_score


def decisions(scores, prior, strength):
    # Used only for grade selection. The adjusted values are not calibrated probabilities.
    return (scores / prior ** strength).argmax(axis=1)


def inner_grade_scores(weights, fold, name, images):
    outputs = []
    config = json.loads((weights / f"fold{fold}.json").read_text())
    for seed in range(config["seeds"]):
        model = F.Net(name, pretrained=False).to(F.DEVICE)
        state = F.torch.load(weights / f"fold{fold}_seed{seed}.pt", map_location="cpu", weights_only=True)
        model.load_state_dict(state)
        outputs.append(F.predict(model, images, bs=6))
    return F.derived(F.mean_out(outputs), config["calibration"])["grade_probs"]


def main():
    tag = "b0_384_aptos_s3"
    archive = json.loads((ROOT / "reports" / f"finetune_{tag}.json").read_text())
    assert archive["grade4"]["labels"] == GRADES
    outer_scores = np.asarray(archive["oof"]["grade_probs"])
    rows, x, grades, _, _ = F.load(ROOT / "data", archive["size"])
    groups = np.array([r["id"] for r in rows])
    y = grades.numpy()
    strat = np.where(y >= 2, 1, np.where(y >= 0, 0, 2))
    candidates = np.full(len(y), -1)
    details = []
    weights = ROOT / "runs" / f"cv_{tag}"
    for fold, (train, test) in enumerate(folds(strat, groups)):
        tr, val = folds(strat[train], groups[train], k=5, seed=7)[0]
        tr, val = train[tr], train[val]
        tr, val = tr[y[tr] >= 0], val[y[val] >= 0]
        assert not set(groups[test]).intersection(groups[train])
        assert not set(groups[tr]).intersection(groups[val])
        counts = np.bincount(y[tr], minlength=4)
        prior = (counts + 1) / (len(tr) + 4)
        inner = inner_grade_scores(weights, fold, archive["model"], x[val])
        trials = [(s, f1_score(y[val], decisions(inner, prior, s), labels=range(4),
                               average="macro", zero_division=0)) for s in (0, .25, .5, .75, 1)]
        strength = max(trials, key=lambda trial: trial[1])[0]
        assert (candidates[test] == -1).all()
        candidates[test] = decisions(outer_scores[test], prior, strength)
        details.append(dict(fold=fold, strength=strength, fit_counts=counts.tolist(),
                            validation_counts=np.bincount(y[val], minlength=4).tolist(),
                            validation_macro_f1=trials))
    assert (candidates >= 0).all()
    keep = y >= 0
    baseline = outer_scores[keep].argmax(1)
    reference = score(y[keep], baseline)
    assert reference["confusion"] == archive["grade4"]["confusion"]
    print(json.dumps(dict(reference=tag, grade_order=GRADES, folds=details, graded_images=int(keep.sum()),
                          graded_patients=len(np.unique(groups[keep])), baseline=reference,
                          candidate=score(y[keep], candidates[keep]),
                          macro_f1_difference_ci95=compare_patients(y[keep], baseline, candidates[keep], groups[keep])),
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
