"""APTOS-only grade head using global and local CNN responses, with a local patient-held-out comparator."""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import timm
import torch
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from grade_specialists import GRADES, GRADE4, ROOT, compare_patients, score
from dataset_report import signature
from preprocess import MEAN, STD, prepare


@torch.inference_mode()
def extract(net, data, rows, device):
    embeddings, hashes = [], []
    for start in range(0, len(rows), 12):
        images = []
        for r in rows[start:start + 12]:
            with Image.open(data / "images" / r["file"]) as img:
                x = prepare(np.asarray(img.convert("RGB")), 384)[0]
            crop = np.rint((x.transpose(1, 2, 0) * STD + MEAN) * 255).clip(0, 255).astype(np.uint8)
            hashes.append(signature(crop))
            images.append(x)
        batch = torch.from_numpy(np.stack(images)).to(device, memory_format=torch.channels_last)
        maps = net.forward_features(batch).flatten(2)
        count = max(1, round(maps.shape[-1] * .05))
        embeddings.append(torch.cat((maps.mean(2), maps.topk(count, dim=2).values.mean(2)), dim=1).cpu().numpy())
        if start and start % 600 == 0:
            print(f"{data.name}: {start}/{len(rows)} images", file=sys.stderr, flush=True)
    return np.concatenate(embeddings), np.stack(hashes)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("aptos", type=Path)
    ap.add_argument("--save-head", required=True, type=Path)
    args = ap.parse_args()
    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    net = timm.create_model("efficientnet_b0.ra_in1k", pretrained=True, num_classes=0).eval()
    net = net.to(device, memory_format=torch.channels_last)
    local = ROOT / "data"
    with (local / "labels.csv").open() as src:
        target = list(csv.DictReader(src))
    with (args.aptos / "labels.csv").open() as src:
        train = list(csv.DictReader(src))
    assert all(r.get("source") == "APTOS2019" and r["dr_category"] in GRADE4 for r in train)
    X, local_hash = extract(net, local, target, device)
    Z, aptos_hash = extract(net, args.aptos, train, device)
    # Compare vessel structure inside the fundus. Global brightness hashes mostly match the shared disc shape.
    cross_match = (aptos_hash @ local_hash.T).max(axis=1) >= .8
    low_signal = np.linalg.norm(aptos_hash, axis=1) < .9
    repeated = aptos_hash @ aptos_hash.T >= .8
    labels = np.array([GRADES.index(GRADE4[r["dr_category"]]) for r in train])
    conflict = (repeated & (labels[:, None] != labels[None, :])).any(axis=1)
    eligible = ~(cross_match | low_signal | conflict)
    fit = []
    for i in np.flatnonzero(eligible):
        if not repeated[i, fit].any():
            fit.append(i)
    yfit = labels[fit]
    assert set(yfit) == set(range(4))
    model = make_pipeline(StandardScaler(), LogisticRegression(C=.01, class_weight="balanced", max_iter=3000))
    model.fit(Z[fit], yfit)
    pred = model.predict_proba(X)
    y = np.array([GRADES.index(GRADE4[r["dr_category"]]) if r["dr_category"] in GRADE4 else -1 for r in target])
    ids = np.array([r["id"] for r in target])
    ref = json.loads((ROOT / "reports/finetune_b0_384_aptos_s3.json").read_text())
    assert ref["grade4"]["labels"] == GRADES
    active = np.asarray(ref["oof"]["grade_probs"])
    keep = y >= 0
    baseline = active[keep].argmax(1)
    assert score(y[keep], baseline)["confusion"] == ref["grade4"]["confusion"]
    results = {}
    for label, scores in (("baseline", active), ("aptos_spatial", pred), ("equal_blend", (active + pred) / 2)):
        yh = scores[keep].argmax(1)
        results[label] = score(y[keep], yh)
        if label != "baseline":
            results[label]["macro_f1_difference_ci95"] = compare_patients(y[keep], baseline, yh, ids[keep])
    scaler, classifier = model.steps[0][1], model.steps[1][1]
    np.savez_compressed(args.save_head, mean=scaler.mean_, scale=scaler.scale_, weights=classifier.coef_,
                        bias=classifier.intercept_, grade_order=np.asarray(GRADES))
    logits = ((X - scaler.mean_) / scaler.scale_) @ classifier.coef_.T + classifier.intercept_
    assert np.array_equal(logits.argmax(1), pred.argmax(1))
    print(json.dumps(dict(backbone="efficientnet_b0.ra_in1k", size=384, device=device,
                          train_manifest_sha256=hashlib.sha256((args.aptos / "labels.csv").read_bytes()).hexdigest(),
                          train_counts=np.bincount(yfit).tolist(), excluded_near_local=int(cross_match.sum()),
                          low_signature_signal=int(low_signal.sum()), conflicting_grade_matches=int(conflict.sum()),
                          excluded_repeat_within_eligible=int(eligible.sum()) - len(fit), grade_order=GRADES, graded_images=int(keep.sum()),
                          graded_patients=len(np.unique(ids[keep])), results=results), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
