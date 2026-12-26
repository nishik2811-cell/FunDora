"""External test of the SERVED model on DeepDRiD (regular fundus), OIA-DDR, IDRiD or Messidor-2. Test-only data: never used for training.

Runs each image through backend/app/inference exactly as the app does (same preprocessing, ensemble, mirrored-view
averaging, calibration, threshold and quality gate). Reports image-level metrics with patient-level bootstrap CIs.

Usage: backend/.venv/bin/python ml/external_eval.py <deepdrid-root> [split ...]
       split defaults to the challenge's held-out evaluation split.
       backend/.venv/bin/python ml/external_eval.py <dir>   (<ddr>/ddr_test from fetch_ddr.py; IDRiD, Messidor-2 from fetch_open.py)
EVAL_WORKERS (default 4) sets how many images are scored at once.
"""
import csv
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from multiprocessing import get_context
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.metrics import cohen_kappa_score, confusion_matrix, f1_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import inference as inf  # noqa: E402
from app.inference import preprocess as pp  # noqa: E402

GRADES = ["no_dr", "mild", "moderate", "severe_pdr"]


def read_xlsx(path: Path) -> list[dict]:
    """First sheet of an .xlsx as dicts (stdlib only: an xlsx is zipped XML)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    z = zipfile.ZipFile(path)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        shared = ["".join(t.text or "" for t in si.iter(f"{{{ns['m']}}}t"))
                  for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns)]
    sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    table = []
    for row in sheet.iter(f"{{{ns['m']}}}row"):
        cells = {}
        for c in row.findall("m:c", ns):
            col = re.match(r"[A-Z]+", c.get("r")).group()
            v = c.find("m:v", ns)
            val = "" if v is None else v.text
            if c.get("t") == "s":
                val = shared[int(val)]
            elif c.get("t") == "inlineStr":
                val = "".join(t.text or "" for t in c.iter(f"{{{ns['m']}}}t"))
            cells[col] = val
        table.append(cells)
    cols = sorted({k for r in table for k in r}, key=lambda k: (len(k), k))
    header = [table[0].get(c, "") for c in cols]
    return [{h: r.get(c, "") for h, c in zip(header, cols)} for r in table[1:]]


def find_split(root: Path, name: str):
    """Label file + image folder for a split. The evaluation split keeps its labels in *labels*.xlsx (its CSVs
    are blank upload templates); the training/validation splits use a CSV."""
    base = root / "regular_fundus_images" / name
    labels = sorted(base.rglob("*labels*.xlsx")) or sorted(p for p in base.rglob("*.csv") if "upload" not in p.name.lower())
    if not labels:
        raise SystemExit(f"no label file under {base}")
    return labels, base


def load_rows(label_files: list[Path], base: Path):
    images = {p.stem: p for p in base.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")}
    recs = {}
    for f in label_files:  # Challenge1 (DR grade) and Challenge2 (quality) label files share image_id
        rs = read_xlsx(f) if f.suffix == ".xlsx" else list(csv.DictReader(open(f, encoding="utf-8-sig")))
        for r in rs:
            r = {k.strip(): (v or "").strip() for k, v in r.items()}
            key = r.get("image_id") or r.get("image_path", "").split("/")[-1].rsplit(".", 1)[0]
            recs.setdefault(key, {}).update({k: v for k, v in r.items() if v != ""})
    rows = []
    for r in recs.values():
        r = {k.strip(): (v or "").strip() for k, v in r.items()}
        img = r.get("image_id") or r.get("image_path", "").split("/")[-1].rsplit(".", 1)[0]
        lvl = r.get("patient_DR_Level") or r.get("DR_Levels") or ""
        # DeepDRiD gives a grade per eye; use the image's own eye grade when present.
        eye = "left" if img.endswith(("l1", "l2")) else "right" if img.endswith(("r1", "r2")) else None
        if eye and r.get(f"{eye}_eye_DR_Level", "") != "":
            lvl = r[f"{eye}_eye_DR_Level"]
        if img in images and lvl != "":
            q = r.get("Overall quality", "")
            rows.append({"image": img, "path": images[img], "patient": str(r.get("patient_id") or img.split("_")[0]),
                         "grade5": int(float(lvl)), "quality_ok": None if q == "" else int(float(q))})
    return rows


DDR_LEVEL = {"No DR": 0, "Mild NPDR": 1, "Moderate NPDR": 2, "Severe NPDR": 3, "PDR": 4, "Ungradable": -1}


TEST_SETS = {  # source prefix in labels.csv: (report name, description, what quality_ok means)
    "OIA-DDR/test": ("ddr_test", "OIA-DDR official test split (CC BY-NC-SA 4.0)", "DDR class 5 (ungradable)"),
    "IDRiD/": ("idrid", "IDRiD disease grading, both parts (CC BY 4.0)", None),
    "Asuncion/": ("paraguay_cal", "Asunción hospital, part kept for choosing the severe cut-off (CC BY 4.0); not a test", None),
    "APTOS2019": ("aptos_cal", "APTOS 2019, tenth kept for choosing the severe cut-off; not a test", None),
    "OIA-DDR/": ("ddr_train_cal", "OIA-DDR train/valid, tenth kept for choosing the severe cut-off (CC BY-NC-SA 4.0); not a test", "DDR class 5 (ungradable)"),
    "Messidor-2": ("messidor2", "Messidor-2, adjudicated grades (research and education only)", "Messidor-2 adjudicated as ungradable"),
}


def load_labels(root: Path):
    """A test-only dataset written by fetch_ddr.py or fetch_open.py. Ungradable images only test the quality gate."""
    rows = list(csv.DictReader(open(root / "labels.csv")))
    kind = next((v for k, v in TEST_SETS.items() if all(r["source"].startswith(k) for r in rows)), None)
    if kind is None or (kind[0].endswith("_cal") and root.name != kind[0]):
        raise SystemExit(f"{root} is not a test-only or set-aside dataset")
    return kind, [{"image": r["id"], "path": root / "images" / r["file"], "patient": r.get("patient") or r["id"],
                   "grade5": DDR_LEVEL[r["dr_category"]],
                   "quality_ok": int(r["dr_category"] != "Ungradable") if kind[2] else None} for r in rows]


def _worker(threads: int):
    import torch
    inf._load()
    torch.set_num_threads(threads)  # after _load, so the workers share the cores instead of each taking all


def _score_row(r: dict):
    pg, q, _ = score(r["path"])
    return {**{k: v for k, v in r.items() if k != "path"}, "probs": pg.round(5).tolist(),
            "gradable": q.gradable, "issues": q.issues, "quality_score": q.score}


def score(path: Path):
    rgb = np.asarray(Image.open(path).convert("RGB"))
    p, _, meta = inf._forward(rgb)
    pg = p["grade"].mean(0)  # same aggregation as inference._predict: per-fold calibrated probs, averaged over folds
    pg = pg / pg.sum()
    q = inf._quality(rgb, meta, float(p["gradable"].mean()))
    return pg, q, meta


def boot_ci(stat, y, p, groups, n=1000, seed=0):
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    idx = {g: np.flatnonzero(groups == g) for g in ug}
    vals = []
    for _ in range(n):
        s = np.concatenate([idx[g] for g in rng.choice(ug, len(ug))])
        if len(np.unique(y[s])) < 2:
            continue
        vals.append(stat(y[s], p[s]))
    return [round(float(np.percentile(vals, 2.5)), 3), round(float(np.percentile(vals, 97.5)), 3)]


def main(root: str, splits: list[str]):
    root = Path(root)
    kind = None
    if (root / "labels.csv").exists():
        kind, rows = load_labels(root)
    else:
        rows = [r for s in splits for r in load_rows(*find_split(root, s))]
    print(f"{len(rows)} labelled images, {len({r['patient'] for r in rows})} patients", flush=True)
    out, meta = [], inf._load()[1]
    workers = int(os.environ.get("EVAL_WORKERS", 4))
    with get_context("spawn").Pool(workers, _worker, (max(1, (os.cpu_count() or 4) // workers),)) as pool:
        for i, o in enumerate(pool.imap(_score_row, rows, chunksize=4)):
            out.append(o)
            if i % 200 == 0:
                print(f"  {i}/{len(rows)}", flush=True)
    thr = meta["calibration"]["thr_referable"]
    P = np.array([o["probs"] for o in out])
    y5 = np.array([o["grade5"] for o in out])
    y4 = np.minimum(y5, 3)  # severe (3) and PDR (4) merged, as the model outputs
    g = np.array([o["patient"] for o in out])
    gate = np.array([o["gradable"] for o in out])
    pref = P[:, 2] + P[:, 3]
    yref = (y5 >= 2).astype(int)
    graded = y5 >= 0

    def block(mask, label):
        y, p, gg, P4, t4 = yref[mask], pref[mask], g[mask], P[mask], y4[mask]
        yh = (p >= thr).astype(int)
        tn, fp, fn, tp = confusion_matrix(y, yh, labels=[0, 1]).ravel()
        pred4 = P4.argmax(1)
        return {
            "subset": label, "n_images": int(mask.sum()), "n_patients": int(len(np.unique(gg))),
            "referable_prevalence": round(float(y.mean()), 3),
            "referable_auc": round(float(roc_auc_score(y, p)), 3), "referable_auc_ci95": boot_ci(roc_auc_score, y, p, gg),
            "referable_sensitivity": round(tp / max(1, tp + fn), 3), "referable_specificity": round(tn / max(1, tn + fp), 3),
            "referable_f1": round(float(f1_score(y, yh)), 3), "referable_confusion": [[int(tn), int(fp)], [int(fn), int(tp)]],
            "any_dr_auc": round(float(roc_auc_score((y5[mask] >= 1).astype(int), 1 - P4[:, 0])), 3),
            "grade4_weighted_f1": round(float(f1_score(t4, pred4, average="weighted", zero_division=0)), 3),
            "grade4_macro_f1": round(float(f1_score(t4, pred4, average="macro", zero_division=0)), 3),
            "grade4_qwk": round(float(cohen_kappa_score(t4, pred4, weights="quadratic")), 3),
            "grade4_confusion": confusion_matrix(t4, pred4, labels=range(4)).tolist(),
        }

    res = {
        "dataset": kind[1] if kind
                   else "DeepDRiD regular fundus (CC BY-SA 4.0), splits: " + ", ".join(splits),
        "model_version": meta["version"], "threshold_referable": thr,
        "grade_support_5class": np.bincount(y5[graded], minlength=5).tolist(),
        "all_images": block(graded, "all images (quality gate ignored)"),
        "gate_passed": block(gate & graded, "images the app's quality gate accepts") if (gate & graded).sum() > 10 else None,
        "quality_gate": {"rejected": int((~gate).sum()), "of": len(out)},
    }
    qo = np.array([o["quality_ok"] if o["quality_ok"] is not None else -1 for o in out])
    if (qo >= 0).any():
        m = qo >= 0
        rej = ~gate[m]
        bad = qo[m] == 0
        res["quality_gate"].update({
            "label": kind[2] if kind else "DeepDRiD 'Overall quality' (1 = adequate, 0 = inadequate)",
            "inadequate_images": int(bad.sum()), "inadequate_rejected": int((rej & bad).sum()),
            "adequate_rejected": int((rej & ~bad).sum()),
        })
    name = kind[0] if kind else "deepdrid_" + re.sub(r"[^a-z0-9]+", "-", "_".join(splits).lower()).strip("-")
    if meta["version"] != (inf._model_dir() / "CURRENT").read_text().strip():
        name += "_" + meta["version"]  # a candidate (DR_MODEL_VERSION) must not overwrite the served model's report
    rep = ROOT / "ml" / "reports" / f"external_{name}.json"
    json.dump({**res, "per_image": out}, open(rep, "w"), indent=1, default=float)
    print(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:] or ["Online-Challenge1&2-Evaluation"])
