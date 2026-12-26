"""Set aside a tenth of a training set for choosing cut-offs. Writes <dir>_fit (train on it) and <dir>_cal (never train on it).

Photos that look the same (overlap.py, cosine >= 0.8) stay on the same side. Images are hard links, so they take no space.

Usage: python ml/holdout.py <dataset-dir> [<dataset-dir> ...]
"""
import csv
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from sklearn.model_selection import StratifiedGroupKFold

from overlap import signatures


def main(src):
    src = Path(src)
    rows = list(csv.DictReader(open(src / "labels.csv")))
    _, A = signatures(src)
    S = A @ A.T >= 0.8
    S[S.sum(1) > 6] = False  # too little detail to compare, as in overlap.py
    i, j = np.where(S & S.T)
    group = connected_components(coo_matrix((np.ones(len(i)), (i, j)), (len(rows),) * 2))[1]
    y = np.array([r["dr_category"] for r in rows])
    fit, cal = next(StratifiedGroupKFold(10, shuffle=True, random_state=0).split(y, y, group))
    assert not set(group[fit]) & set(group[cal])
    print(f"{src.name}: {len(rows)} photos in {len(set(group))} groups")
    for part, idx in (("fit", fit), ("cal", cal)):
        out = src.with_name(f"{src.name}_{part}")
        (out / "images").mkdir(parents=True)
        with open(out / "labels.csv", "w", newline="") as f:
            w = csv.DictWriter(f, rows[0].keys())
            w.writeheader()
            for k in sorted(idx):
                w.writerow(rows[k])
                os.link(src / "images" / rows[k]["file"], out / "images" / rows[k]["file"])
        print(f"  {out.name}: {len(idx)}", dict(Counter(y[idx])))


if __name__ == "__main__":
    for d in sys.argv[1:]:
        main(d)
