"""Decode the hackathon parquet into PNGs + labels.csv. Source file is read-only.

Usage: python ml/decode.py ~/Downloads/dr-training-dataset.parquet ml/data
"""
import csv
import hashlib
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from PIL import Image

SIDE = 512


def decode_vector(s: str) -> np.ndarray:
    a = np.array(s.split(","), dtype=np.float32)
    if a.size != SIDE * SIDE * 3:
        raise ValueError(f"expected {SIDE*SIDE*3} values, got {a.size}")
    if not np.isfinite(a).all() or a.min() < 0 or a.max() > 255 or not np.all(a == np.round(a)):
        raise ValueError("pixel values must be finite integers in [0, 255]")
    return a.astype(np.uint8).reshape(SIDE, SIDE, 3)


def main(src: str, out: str) -> None:
    out_dir = Path(out)
    (out_dir / "images").mkdir(parents=True, exist_ok=True)
    rows = pq.read_table(src).to_pylist()
    fields = ["row", "id", "dr_category", "macular_edema", "image_quality", "gender", "file", "sha1", "error"]
    with open(out_dir / "labels.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for i, r in enumerate(rows):
            rec = {k: r.get(k) for k in ["id", "dr_category", "macular_edema", "image_quality", "gender"]}
            rec.update(row=i, file="", sha1="", error="")
            try:
                img = decode_vector(r["image_vector"])
                name = f"{i:04d}_{r['id']}.png"
                Image.fromarray(img).save(out_dir / "images" / name)
                rec.update(file=name, sha1=hashlib.sha1(img.tobytes()).hexdigest())
            except Exception as e:  # keep the row, record why it failed
                rec["error"] = str(e)
            w.writerow(rec)
    print(f"decoded {len(rows)} rows -> {out_dir}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
