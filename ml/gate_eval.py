"""Test the app's image-quality check on MSHF (Jin et al., Scientific Data 2023; CC BY 4.0; figshare 21507564): 302 photos
from a portable camera and 500 from clinic cameras, each marked good or not by three raters. Test only, never training.
The 500 ultra-widefield images are left out: the app does not accept that kind of photo.

The label is the published 'Overall' one, except for DR-ZJU: that tab of MSHF_quality_scores.xlsx holds broken formulas (all
0), so its 187 labels are the majority of the three raters in Individual_scores. On the other tabs that majority agrees with
the published label for 96.6% of images; the script stops if it falls below 95%.

This only describes the current check. No threshold may be chosen from these numbers and then reported on the same images.
`score_auc` tells the two failure types apart: high AUC with many good photos rejected means the cut-off is too strict;
low AUC means the score does not measure what the raters call good.

Usage: python ml/gate_eval.py <MSHF zip> [labels]     ("labels" only prepares and checks the images and labels)
"""
import csv
import io
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from multiprocessing import get_context
from pathlib import Path

GROUPS = {"Local1": "portable", "Local2": "portable", "DR-XJU": "clinic", "DR-ZJU": "clinic", "Glaucoma": "clinic", "Healthy": "clinic"}
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def sheets(data: bytes):
    w = zipfile.ZipFile(io.BytesIO(data))
    text = ["".join(t.text or "" for t in s.iter(NS + "t")) for s in ET.fromstring(w.read("xl/sharedStrings.xml"))]
    target = {r.get("Id"): "xl/" + r.get("Target") for r in ET.fromstring(w.read("xl/_rels/workbook.xml.rels"))}
    for s in ET.fromstring(w.read("xl/workbook.xml")).iter(NS + "sheet"):
        rows = []
        for r in ET.fromstring(w.read(target[s.get(RID)])).iter(NS + "row"):
            cells = {re.sub(r"\d", "", c.get("r")): (c.get("t"), c.findtext(NS + "v")) for c in r}
            rows.append({k: text[int(v)] if t == "s" else v for k, (t, v) in cells.items() if v is not None})
        yield s.get("name"), rows


def labels(z):
    """image name -> 1 good / 0 not good"""
    stem = lambda r: re.sub(r"\.jpg$", "", r.get("A", "").strip(), flags=re.I)  # noqa: E731  (two names lack .jpg)
    (_, rows), = sheets(z.read("MSHF dataset 2.0/Individual_scores.xlsx.xlsx"))
    votes = {stem(r): [int(r[c]) for c in "EJO"] for r in rows if r.get("E") in ("0", "1")}
    good, published, differ = {k: int(sum(v) >= 2) for k, v in votes.items()}, 0, 0
    for name, rows in sheets(z.read("MSHF dataset 2.0/MSHF_quality_scores.xlsx")):
        if name == "DR-ZJU":
            continue
        for r in rows:
            if r.get("E") in ("0", "1"):
                published += 1
                differ += good[stem(r)] != int(r["E"])
                good[stem(r)] = int(r["E"])
    if len(good) != 1302 or published != 1302 - 187 or differ > 0.05 * published:
        raise SystemExit(f"{len(good)} images, {published} published labels, {differ} against the raters' majority")
    print(f"published labels: {published}, {differ} differ from the raters' majority")
    return good


def main(src, only_labels):
    z = zipfile.ZipFile(src)
    good, out = labels(z), Path(src).resolve().parent.parent / "mshf"
    (out / "images").mkdir(parents=True, exist_ok=True)
    rows = []
    for m in z.namelist():
        p = Path(m)
        group = p.stem.rsplit("-", 1)[0]
        if m.startswith("MSHF dataset 2.0/Original/") and group in GROUPS and p.suffix.lower() == ".jpg":
            f = out / "images" / p.name
            f.write_bytes(z.read(m))
            rows.append({"image": p.stem, "path": f, "group": group, "camera": GROUPS[group], "good": good[p.stem]})
    if len(rows) != 802:
        raise SystemExit(f"{len(rows)} images, expected 802")
    with open(out / "labels.csv", "w", newline="") as f:
        csv.writer(f).writerows([["image", "group", "camera", "good"], *([r["image"], r["group"], r["camera"], r["good"]] for r in rows)])
    print({g: dict(Counter(r["good"] for r in rows if r["group"] == g)) for g in GROUPS}, flush=True)
    if only_labels:
        return
    from sklearn.metrics import roc_auc_score

    import external_eval as E
    meta, scored = E.inf._load()[1], []
    workers = int(os.environ.get("EVAL_WORKERS", 4))
    with get_context("spawn").Pool(workers, E._worker, (max(1, (os.cpu_count() or 4) // workers),)) as pool:
        for i, o in enumerate(pool.imap(E._score_row, rows, chunksize=4)):
            scored.append(o)
            if i % 200 == 0:
                print(f"  {i}/{len(rows)}", flush=True)

    def block(rs):
        ok, bad = [r for r in rs if r["good"]], [r for r in rs if not r["good"]]
        return {"images": len(rs), "good": len(ok), "good_rejected": sum(not r["gradable"] for r in ok),
                "poor": len(bad), "poor_rejected": sum(not r["gradable"] for r in bad),
                "why_good_rejected": dict(Counter(i for r in ok for i in r["issues"]).most_common()),
                "score_auc": round(float(roc_auc_score([r["good"] for r in rs], [r["quality_score"] for r in rs])), 3) if ok and bad else None}

    res = {"dataset": "MSHF (CC BY 4.0), without ultra-widefield", "model_version": meta["version"],
           "thr_gradable": meta["calibration"]["thr_gradable"], "label": "published 'Overall'; DR-ZJU: majority of three raters",
           **{c: block([r for r in scored if r["camera"] == c]) for c in ("portable", "clinic")},
           "groups": {g: block([r for r in scored if r["group"] == g]) for g in GROUPS}}
    name = "gate_mshf" if meta["version"] == (E.inf._model_dir() / "CURRENT").read_text().strip() else f"gate_mshf_{meta['version']}"
    json.dump({**res, "per_image": scored}, open(E.ROOT / "ml" / "reports" / f"{name}.json", "w"), indent=1, default=float)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2:] == ["labels"])
