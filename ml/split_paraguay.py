"""Split the Asunción (Paraguay) set from fetch_open.py into training and cut-off-tuning parts.

Left out: any photo whose vessels match a photo in a test set (overlap.py, cosine >= 0.8), and all but one of each group
of repeats (every copy when their grades disagree). The rest is split 80/20 by grade:
  <out>/paraguay_train  -> finetune.py --extra
  <out>/paraguay_cal    -> choosing the "severe" cut-off (severe_cutoff.py); never trained on, never reported as a test

Usage: python ml/split_paraguay.py <paraguay-dir> <out> <test-dir> [<test-dir> ...]
"""
import csv
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.model_selection import train_test_split

from cv import GRADE4
from overlap import signatures


def main(src, out, *tests):
    src, out = Path(src), Path(out)
    rows = list(csv.DictReader(open(src / "labels.csv")))
    _, A = signatures(src)
    in_test = np.zeros(len(rows), bool)
    for t in tests:
        in_test |= (A @ signatures(t)[1].T >= 0.8).any(1)
    grade = [GRADE4[r["dr_category"]] for r in rows]
    group = list(range(len(rows)))  # repeats share the smallest index of their chain
    for i, j in zip(*np.where(np.triu(A @ A.T, 1) >= 0.8)):
        a, b = sorted((group[i], group[j]))
        group = [a if g == b else g for g in group]
    keep = []
    for g in sorted(set(group)):
        m = [i for i in range(len(rows)) if group[i] == g]
        if not in_test[m].any() and len({grade[i] for i in m}) == 1:
            keep.append(m[0])
    print(f"{len(rows)} photos: {in_test.sum()} resemble a test photo, {len(set(group))} after merging repeats, {len(keep)} kept")
    parts = train_test_split(keep, test_size=0.2, random_state=0, stratify=[rows[i]["source"] for i in keep])
    for name, idx in zip(("paraguay_train", "paraguay_cal"), parts):
        (out / name / "images").mkdir(parents=True)
        with open(out / name / "labels.csv", "w", newline="") as f:
            w = csv.DictWriter(f, rows[0].keys())
            w.writeheader()
            for i in sorted(idx):
                w.writerow(rows[i])
                os.link(src / "images" / rows[i]["file"], out / name / "images" / rows[i]["file"])
        print(name, len(idx), dict(Counter(rows[i]["dr_category"] for i in idx)))
    assert not set(parts[0]) & set(parts[1])


if __name__ == "__main__":
    main(*sys.argv[1:])
