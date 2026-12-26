"""Look for the same photo in two datasets by comparing vessel structure.

Each retina is cropped to its disc and scaled to 512 px first, so resolution and black borders don't matter. Pairs at
cosine >= 0.8 are reported, the cut-off dataset_report.py uses. The self-test prints how many altered copies are still
recognised: resized and re-saved ones should be; ones trimmed into the retina often are not. It finds the same photo,
not the same patient photographed twice. Images matching more than 5 others show too little detail to compare and are
counted as `vague`.

Usage: python ml/overlap.py <dataset-dir> <other-dataset-dir> [...]   (dirs hold labels.csv + images/)
"""
import csv
import hashlib
import io
import os
import sys
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from dataset_report import signature
from preprocess import crop_square, geometry, retina_mask

CACHE = Path(__file__).parent / "runs" / "signatures"


def sig(path, change=None):
    im = Image.open(path).convert("RGB")
    im.thumbnail((1024, 1024))
    if change:
        im = change(im)
    rgb = np.array(im)
    m = retina_mask(rgb)
    rgb[~m] = 0
    crop, _ = crop_square(rgb, geometry(m))
    return signature(cv2.resize(np.ascontiguousarray(crop), (512, 512), interpolation=cv2.INTER_AREA)).astype(np.float32)


def signatures(d):
    d = Path(d).resolve()
    files = [r["file"] for r in csv.DictReader(open(d / "labels.csv"))]
    cache = CACHE / f"{d.name}_{hashlib.md5(str(d).encode()).hexdigest()[:6]}_{len(files)}.npy"
    if not cache.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        with Pool(int(os.environ.get("WORKERS", 4)), cv2.setNumThreads, (1,)) as pool:
            np.save(cache, np.array(pool.map(sig, [d / "images" / f for f in files], chunksize=16)))
    return files, np.load(cache)


def resaved(im):
    buf = io.BytesIO()
    im.resize((640, int(640 * im.height / im.width))).save(buf, "JPEG", quality=75)
    return Image.open(buf).convert("RGB")


def trimmed(im):
    w, h = im.size
    return im.crop((int(w * .02), int(h * .02), int(w * .98), int(h * .98)))


if __name__ == "__main__":
    a_files, A = signatures(sys.argv[1])
    sample = [Path(sys.argv[1]) / "images" / f for f in a_files[:: max(1, len(a_files) // 40)][:40]]
    for change in (resaved, trimmed):
        c = [float(sig(p) @ sig(p, change)) for p in sample]
        print(f"self-test: {sum(x >= .8 for x in c)}/{len(c)} {change.__name__} copies recognised")
    for other in sys.argv[1:]:
        b_files, B = signatures(other)
        S = A @ B.T
        if other == sys.argv[1]:
            S = np.triu(S, 1)
        vague = (S >= 0.8).sum(1) > 5
        S[vague] = 0
        i, j = np.where(S >= 0.8)
        print(f"{Path(sys.argv[1]).name} vs {Path(other).name}: {len(i)} pairs, {vague.sum()} vague, highest {S.max():.2f}",
              [(a_files[x], b_files[y], round(float(S[x, y]), 2)) for x, y in list(zip(i, j))[:5]], flush=True)
