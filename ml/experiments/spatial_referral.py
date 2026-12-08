"""Matched, patient-held-out referral evaluation of the frozen APTOS spatial head / CNN blend."""
import hashlib
import json

import numpy as np
import timm
from scipy.special import softmax

from grade_prior import inner_grade_scores
from grade_specialists import GRADES, ROOT
from spatial_grade import extract
from cv import binary_metrics, folds
from nested_threshold import pick
import finetune as F


def main():
    tag = "b0_384_aptos_s3"
    weights = ROOT / "runs" / f"cv_{tag}"
    trained_head = ROOT / "experiments/spatial_grade.npz"
    archive = json.loads((ROOT / "reports" / f"finetune_{tag}.json").read_text())
    rows, x, grades, _, _ = F.load(ROOT / "data", archive["size"])
    groups = np.array([r["id"] for r in rows])
    y = grades.numpy()
    strat = np.where(y >= 2, 1, np.where(y >= 0, 0, 2))
    net = timm.create_model("efficientnet_b0.ra_in1k", pretrained=True, num_classes=0).eval().to(F.DEVICE)
    X, _ = extract(net, ROOT / "data", rows, F.DEVICE)
    with np.load(trained_head, allow_pickle=False) as h:
        assert h["grade_order"].tolist() == GRADES
        scores = softmax(((X - h["mean"]) / h["scale"]) @ h["weights"].T + h["bias"], axis=1)
    spatial = scores[:, 2:].sum(axis=1)
    cnn = np.asarray(archive["oof"]["referable"])
    blend = (cnn + spatial) / 2
    thresholds = np.full((2, len(rows)), np.nan)
    fold_thresholds = []
    for fold, (train, test) in enumerate(folds(strat, groups)):
        _, val = folds(strat[train], groups[train], k=5, seed=7)[0]
        val = train[val]
        val = val[y[val] >= 0]
        assert not set(groups[test]).intersection(groups[train])
        inner = inner_grade_scores(weights, fold, archive["model"], x[val])[:, 2:].sum(axis=1)
        fitted = [pick(p, y[val] >= 2, .90) for p in (inner, (inner + spatial[val]) / 2)]
        thresholds[:, test] = np.array(fitted)[:, None]
        fold_thresholds.append(fitted)
    assert np.isfinite(thresholds).all()
    keep = y >= 0
    label = y[keep] >= 2
    results = {}
    for i, (name, p) in enumerate((("cnn", cnn), ("blend", blend))):
        results[name] = binary_metrics(label, p[keep], thresholds[i, keep])
    by_patient = []
    for patient in np.unique(groups[keep]):
        ix = groups[keep] == patient
        pair = []
        for i, scores in enumerate((cnn, blend)):
            flagged = scores[keep][ix] >= thresholds[i, keep][ix]
            truth = label[ix]
            pair.append([np.sum(flagged & truth), np.sum(flagged & ~truth),
                         np.sum(~flagged & truth), np.sum(~flagged & ~truth)])
        by_patient.append(pair)
    by_patient = np.array(by_patient)
    rng = np.random.default_rng(42)
    diffs = []
    for _ in range(2000):
        tp, fp, fn, tn = by_patient[rng.integers(len(by_patient), size=len(by_patient))].sum(axis=0).T
        if (tp + fn).min() and (tn + fp).min():
            stats = np.stack([2 * tp / (2 * tp + fp + fn), tp / (tp + fn), tn / (tn + fp)])
            diffs.append(stats[:, 1] - stats[:, 0])
    intervals = dict(zip(["f1", "sensitivity", "specificity"], np.percentile(diffs, [2.5, 97.5], axis=0).T.tolist()))
    print(json.dumps(dict(head_sha256=hashlib.sha256(trained_head.read_bytes()).hexdigest(),
                          procedure="Threshold per arm fitted to the same inner validation patients; 90% sensitivity target",
                          grade_order=GRADES, graded_images=int(keep.sum()), graded_patients=len(np.unique(groups[keep])),
                          thresholds_cnn_blend=fold_thresholds, results=results, paired_difference_ci95=intervals), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
