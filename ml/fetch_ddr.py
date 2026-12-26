"""Import OIA-DDR's DR-grading subset (13,673 images, CC BY-NC-SA 4.0) from a downloaded zip.

The authors' Google Drive copy (https://github.com/nkicsl/DDR-dataset) is usually over its download quota, so use the
full re-upload on Kaggle (~14 GB; its "MIT" tag is the uploader's, the authors' licence is what applies):

  kaggle datasets download samriddhibagchi/ddr-dataset-credits-to-authors -p <dir>
  python ml/fetch_ddr.py <dir>/ddr-dataset-credits-to-authors.zip <out>

Writes two dirs in the decode.py layout (labels.csv + images/):
  <out>/ddr_train  official train + valid, longest side 1024 px, JPEG q95 -> finetune.py --extra
  <out>/ddr_test   official test, original bytes -> external_eval.py only, never training
Training images whose bytes also occur in the test split are dropped. DDR has no patient ids, so each image is its own
group. Images outside class 5 count as gradable: DDR's graders judged quality and put unusable images in class 5.
The import stops if the split or class counts differ from the published ones.
"""
import csv
import hashlib
import io
import sys
import zipfile
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

from PIL import Image

NAMES = {0: "No DR", 1: "Mild NPDR", 2: "Moderate NPDR", 3: "Severe NPDR", 4: "PDR", 5: "Ungradable"}
SPLITS = {"train": 6835, "valid": 2733, "test": 4105}
CLASSES = {0: 6266, 1: 630, 2: 4477, 3: 236, 4: 913, 5: 1151}
MAX_SIDE = 1024
_zip = None


def _open(path):
    global _zip
    _zip = zipfile.ZipFile(path)


def _save(job):
    """Decode one image fully (a truncated file must not pass) and write it; returns (member, md5, error)."""
    member, dest, resize = job
    data = _zip.read(member)
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        if resize:
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
            im.save(dest, quality=95)
        else:
            dest.write_bytes(data)
        return member, hashlib.md5(data).hexdigest(), None
    except Exception as e:
        return member, None, f"{type(e).__name__}: {e}"


def main(src: str, out: str) -> None:
    z = zipfile.ZipFile(src)
    by_split: dict[str, dict[str, str]] = {s: {} for s in SPLITS}
    labels: dict[str, dict[str, int]] = {}
    for m in z.namelist():
        parts = Path(m).parts
        if "DR_grading" not in parts:
            continue
        rest = parts[parts.index("DR_grading") + 1:]
        if len(rest) == 1 and Path(m).stem in SPLITS and m.endswith(".txt"):
            pairs = (line.split() for line in z.read(m).decode().splitlines() if line.strip())
            labels[Path(m).stem] = {name: int(label) for name, label in pairs}
        elif len(rest) == 2 and rest[0] in SPLITS and rest[1].lower().endswith((".jpg", ".jpeg", ".png")):
            by_split[rest[0]][rest[1]] = m

    for s, n in SPLITS.items():
        if len(labels.get(s, {})) != n or set(labels[s]) != set(by_split[s]):
            raise SystemExit(f"{s}: {len(labels.get(s, {}))} labels, {len(by_split[s])} images, expected {n} matching")
    counts = Counter(v for d in labels.values() for v in d.values())
    if dict(counts) != CLASSES:
        raise SystemExit(f"class counts {dict(counts)} differ from the published {CLASSES}")

    out_dir = Path(out)
    info, jobs = {}, []
    for s in SPLITS:
        d = out_dir / ("ddr_test" if s == "test" else "ddr_train")
        (d / "images").mkdir(parents=True, exist_ok=True)
        for name, member in by_split[s].items():
            info[member] = (s, name)
            jobs.append((member, d / "images" / f"{Path(name).stem}.jpg", s != "test"))
    with Pool(12, _open, (src,)) as pool:
        results = pool.map(_save, jobs, chunksize=32)

    bad = [(m, e) for m, _, e in results if e]
    test_md5 = {h for m, h, _ in results if h and info[m][0] == "test"}
    rows = {"ddr_train": [], "ddr_test": []}
    dropped = 0
    for (member, md5, err), (_, dest, _r) in zip(results, jobs):
        s, name = info[member]
        if err:
            continue
        if s != "test" and md5 in test_md5:
            dest.unlink()
            dropped += 1
            continue
        label = labels[s][name]
        rows["ddr_test" if s == "test" else "ddr_train"].append(
            {"id": f"ddr_{dest.stem}", "dr_category": NAMES[label], "macular_edema": "",
             "image_quality": "" if label == 5 else "Gradable", "file": dest.name, "source": f"OIA-DDR/{s}"})
    for d, rs in rows.items():
        with open(out_dir / d / "labels.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["row", "id", "dr_category", "macular_edema", "image_quality", "file", "source"])
            w.writeheader()
            w.writerows({"row": i, **r} for i, r in enumerate(rs))
        print(d, len(rs), dict(Counter(r["dr_category"] for r in rs)))
    print(f"unreadable: {len(bad)} {bad[:5]}; training images dropped as copies of test images: {dropped}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
