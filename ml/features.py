"""Extract frozen ImageNet-backbone embeddings (mean of original + horizontal flip).
Cached to ml/runs/features/<backbone>_<size>.npy in labels.csv row order.

Usage: python ml/features.py ml/data efficientnet_b0.ra_in1k 384 [more backbones...]
"""
import csv
import sys
from pathlib import Path

import numpy as np
import timm
import torch
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from preprocess import prepare  # noqa: E402

torch.manual_seed(0)


@torch.no_grad()
def extract(data: Path, name: str, size: int) -> np.ndarray:
    model = timm.create_model(name, pretrained=True, num_classes=0).eval()
    rows = list(csv.DictReader(open(data / "labels.csv")))
    feats = []
    for i in range(0, len(rows), 16):
        xs = [prepare(np.asarray(Image.open(data / "images" / r["file"]).convert("RGB")), size)[0] for r in rows[i:i + 16]]
        x = torch.from_numpy(np.stack(xs))
        feats.append(((model(x) + model(torch.flip(x, dims=[3]))) / 2).numpy())
    return np.concatenate(feats)


if __name__ == "__main__":
    data, size = Path(sys.argv[1]), int(sys.argv[-1])
    out = Path(__file__).parent / "runs" / "features"
    out.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[2:-1]:
        f = extract(data, name, size)
        np.save(out / f"{name}_{size}.npy", f)
        print(name, size, f.shape, flush=True)
