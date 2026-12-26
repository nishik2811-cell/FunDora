"""Import downloaded datasets into the decode.py layout (labels.csv + images/).

  idrid     https://zenodo.org/records/17219542  "B. Disease Grading.zip"; Porwal et al., Data 2018, 3(3), 25.
            CC BY 4.0. 516 images from India, original bytes. External test only, never training. Six photos occur
            twice: one copy is kept, or neither when the two grades disagree about referral.
  paraguay  https://zenodo.org/records/4891308; Castillo Benitez et al., Data in Brief 2021, 36, 107068.
            CC BY 4.0. 1,437 images, longest side 1024 px -> finetune.py --extra. Very severe NPDR counts as severe NPDR and
            advanced PDR as PDR.
  messidor2 https://www.adcis.net/en/third-party/messidor2/ (request form; research and education only, no copying).
            Join IMAGES.zip.001-004 into <dir>/download/IMAGES.zip and put messidor-2.csv beside it; the adjudicated
            grades go in <dir>/grades/messidor_data.csv (kaggle google-brain/messidor2-dr-grades, CC0).
            1,748 images, original bytes. External test only, never training. Two images per examination.

IDRiD and Paraguay have no patient IDs or quality labels. IDRiD's macular edema risk (0-2, from exudate position) is kept in its own
column because it is not the same target as the hackathon's yes/no label. Stops if counts differ from the published ones.

Usage: python ml/fetch_open.py idrid|paraguay|messidor2 <zip> <out-dir>
"""
import csv
import hashlib
import io
import re
import sys
import zipfile
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

from fetch_ddr import NAMES, _open, _save

PARAGUAY = {1: (0, 711), 2: (1, 6), 3: (2, 110), 4: (3, 210), 5: (3, 139), 6: (4, 116), 7: (4, 145)}  # folder: grade, count


def idrid(z):
    rows = []
    for part, letter, n in (("Training", "a", 413), ("Testing", "b", 103)):
        name = next(m for m in z.namelist() if m.endswith(f"{letter}. IDRiD_Disease Grading_{part} Labels.csv"))
        labels = [r for r in csv.reader(io.TextIOWrapper(z.open(name), "utf-8-sig")) if r and r[0].startswith("IDRiD_")]
        if len(labels) != n:
            raise SystemExit(f"IDRiD {part}: {len(labels)} labels, expected {n}")
        folder = next(m for m in z.namelist() if m.endswith(f"{letter}. {part} Set/"))
        for r in labels:  # the same image numbers are used in both parts
            rows.append((f"{folder}{r[0]}.jpg", f"{part.lower()}_{r[0]}", int(r[1]), r[2].strip(), f"IDRiD/{part.lower()}"))
    copies = defaultdict(list)
    for r in rows:
        copies[hashlib.md5(z.read(r[0])).hexdigest()].append(r)
    return [c[0] for c in copies.values() if len({r[2] >= 2 for r in c}) == 1]


def paraguay(z):
    rows = []
    for m in z.namelist():
        hit = re.match(r"(\d)\. [^/]+/(\d+)\.jpg$", m)
        if hit:
            k = int(hit[1])
            rows.append((m, f"{k}_{hit[2]}", PARAGUAY[k][0], "", f"Asuncion/{k}"))
    got = Counter(r[4] for r in rows)
    if got != Counter({f"Asuncion/{k}": n for k, (_, n) in PARAGUAY.items()}):
        raise SystemExit(f"class counts differ from the published ones: {got}")
    return rows


def messidor2(z):
    base = Path(z.filename).parent
    members = {Path(m).name.lower(): m for m in z.namelist() if not m.endswith("/")}
    exam = {}
    for i, r in enumerate(csv.reader(open(base / "messidor-2.csv"), delimiter=";")):
        exam.update({x.strip().lower(): f"exam{i}" for x in r})
    rows = []
    for r in csv.DictReader(open(base.parent / "grades" / "messidor_data.csv")):
        # the grade file writes .jpg where the zip has .JPG
        k = r["image_id"].lower()
        g = int(r["adjudicated_dr_grade"]) if r["adjudicated_gradable"] == "1" else 5
        rows.append((members[k], Path(k).stem, g, r["adjudicated_dme"], "Messidor-2", exam[k]))
    if len(rows) != 1748 or len({r[5] for r in rows}) != 874:
        raise SystemExit(f"{len(rows)} images, {len({r[5] for r in rows})} examinations, expected 1748 and 874")
    return rows


def main(which, src, out):
    rows = {"idrid": idrid, "paraguay": paraguay, "messidor2": messidor2}[which](zipfile.ZipFile(src))
    ext = lambda m: ".jpg" if which == "paraguay" else Path(m).suffix.lower()  # noqa: E731
    img = Path(out) / "images"
    img.mkdir(parents=True, exist_ok=True)
    with Pool(4, _open, (src,)) as pool:
        res = pool.map(_save, [(m, img / (stem + ext(m)), which == "paraguay") for m, stem, *_ in rows], chunksize=8)
    bad = [(m, e) for m, _, e in res if e]
    if bad:
        raise SystemExit(f"{len(bad)} unreadable images: {bad[:5]}")
    with open(Path(out) / "labels.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["row", "id", "dr_category", "macular_edema", "image_quality", "file", "source", "edema_risk", "patient"])
        for i, (m, stem, g, risk, source, *patient) in enumerate(rows):
            w.writerow([i, f"{which}_{stem}", NAMES[g], "", "", stem + ext(m), source, risk, *(patient or [f"{which}_{stem}"])])
    same = len(res) - len({h for _, h, _ in res})
    print(which, len(rows), dict(Counter(NAMES[r[2]] for r in rows)), "edema risk", dict(Counter(r[3] for r in rows)), "identical files:", same)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
