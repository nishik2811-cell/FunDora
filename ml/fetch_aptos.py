"""Stream APTOS 2019 (Kaggle) straight onto external storage, unzipping on the fly. The ~9 GB zip is never stored,
so FAT32's 4 GB file limit and the small internal disk don't matter.

Only the labelled training split is kept (train.csv + train_images). Each image is resized so its longest side is
1024 px and saved as JPEG q95 (~0.2 MB). Output uses the same layout as decode.py, so `finetune.py --extra <out>`
can use it directly: labels.csv (id, dr_category, macular_edema, image_quality, file) + images/.

APTOS has no patient ids, so each image is its own group. External data only ever enters training folds.

Usage: python ml/fetch_aptos.py "/run/media/<user>/<drive>/FunDora-data/aptos"
Credentials: ~/.kaggle/kaggle.json (username + key) or ~/.kaggle/access_token (API token). Competition rules
must be accepted on kaggle.com first.
"""
import csv
import io
import json
import sys
from pathlib import Path

import httpx
from PIL import Image
from stream_unzip import stream_unzip

COMP = "aptos2019-blindness-detection"
URL = f"https://www.kaggle.com/api/v1/competitions/data/download-all/{COMP}"
NAMES = {0: "No DR", 1: "Mild NPDR", 2: "Moderate NPDR", 3: "Severe NPDR", 4: "PDR"}
MAX_SIDE = 1024


def auth() -> dict:
    home = Path.home() / ".kaggle"
    if (home / "access_token").exists():
        return {"headers": {"Authorization": f"Bearer {(home / 'access_token').read_text().strip()}"}}
    if (home / "kaggle.json").exists():
        k = json.loads((home / "kaggle.json").read_text())
        return {"auth": (k["username"], k["key"])}
    raise SystemExit("No Kaggle credentials in ~/.kaggle (kaggle.json or access_token).")


def chunks(resp, size=1 << 20):
    yield from resp.iter_bytes(size)


def main(out: str) -> None:
    out_dir = Path(out)
    img_dir = out_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    labels: dict[str, int] = {}
    saved: list[str] = []
    a = auth()
    with httpx.stream("GET", URL, follow_redirects=True, timeout=httpx.Timeout(30, read=300), **a) as r:
        if r.status_code in (401, 403):
            raise SystemExit(f"Kaggle refused access ({r.status_code}). Accept the competition rules on kaggle.com and check the token.")
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        for name, _size, file_chunks in stream_unzip(chunks(r)):
            name = name.decode()
            if name == "train.csv":
                rows = list(csv.DictReader(io.StringIO(b"".join(file_chunks).decode())))
                labels = {row["id_code"]: int(row["diagnosis"]) for row in rows}
                continue
            if name.startswith("train_images/") and name.endswith(".png"):
                data = b"".join(file_chunks)
                stem = Path(name).stem
                with Image.open(io.BytesIO(data)) as im:
                    im = im.convert("RGB")
                    im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
                    im.save(img_dir / f"{stem}.jpg", quality=95)
                saved.append(stem)
                if len(saved) % 250 == 0:
                    print(f"{len(saved)} images saved ({r.num_bytes_downloaded / 1e9:.1f}/{total / 1e9:.1f} GB)", flush=True)
            else:
                for _ in file_chunks:  # skip test images / other files without keeping them
                    pass
    missing = [s for s in saved if s not in labels]
    with open(out_dir / "labels.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["row", "id", "dr_category", "macular_edema", "image_quality", "file", "source"])
        w.writeheader()
        for i, s in enumerate(x for x in saved if x in labels):
            w.writerow({"row": i, "id": f"aptos_{s}", "dr_category": NAMES[labels[s]], "macular_edema": "",
                        "image_quality": "", "file": f"{s}.jpg", "source": "APTOS2019"})
    print(f"done: {len(saved) - len(missing)} labelled images -> {out_dir} ({len(missing)} without labels skipped)")


if __name__ == "__main__":
    main(sys.argv[1])
