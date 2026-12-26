"""Does a per-clinic cut-off fix the served model's low sensitivity on new cameras? No retraining.

Rules, fixed 2026-12-25 before the DDR calibration images were scored:
- The cut-off is the highest one that flags at least TARGET of the referable eyes in a small labelled sample from the
  clinic. TARGET is 0.85 (main result) and 0.90 (the project's original goal), with samples of 50, 100, 200 and 500.
- DDR: samples come from a random pool of official train+valid images (original files, never seen by the served
  model); results come from the official test split. DeepDRiD: samples come from the validation split, results from the
  evaluation split; whole patients are drawn.
- Main result: images the app's quality check accepts, 200-image sample, TARGET 0.85, median of 1,000 draws. It works if
  median sensitivity >= 0.80 and median specificity >= 0.70 on DDR, and sensitivity beats the current 0.53 on DeepDRiD.
- Known beforehand: a trial that drew samples from DDR's own test split gave about 85% / 77% on all graded images. That
  trial suggested this test, so DDR test is not untouched evidence; the new part is that the cut-off comes from elsewhere.
- Only valid for a model that was not trained on DDR.

Usage: backend/.venv/bin/python ml/site_threshold.py score <ddr-zip> [n]   scores the DDR pool (default 1200 images)
       backend/.venv/bin/python ml/site_threshold.py report                writes ml/reports/site_threshold.json
"""
import csv
import json
import os
import sys
import zipfile
from multiprocessing import get_context
from pathlib import Path

import numpy as np

import external_eval as E

REPORTS = E.ROOT / "ml" / "reports"
POOL = E.ROOT / "ml" / "runs" / "site_ddr_pool.json"  # gitignored
CURRENT_THR, SIZES, TARGETS, DRAWS = 0.53, (50, 100, 200, 500), (0.85, 0.90), 1000


def cutoff(p, y, target):
    """Highest cut-off that still flags at least `target` of the referable eyes (score >= cut-off is a flag)."""
    pos = np.sort(p[y])
    return pos[int(np.floor((1 - target) * len(pos) + 1e-9))] if len(pos) else None


def sens_spec(p, y, t):
    return float((p[y] >= t).mean()), float((p[~y] < t).mean())


def score(zip_path, n):
    root = Path(zip_path).resolve().parents[1]
    rows = [r for r in csv.DictReader(open(root / "ddr_train" / "labels.csv")) if r["dr_category"] != "Ungradable"]
    rows = [rows[i] for i in np.random.default_rng(0).permutation(len(rows))[:n]]
    out = root / "ddr_pool"  # originals: ddr_train holds 1024 px copies, but the test split is full size
    out.mkdir(exist_ok=True)
    z = zipfile.ZipFile(zip_path)
    member = {Path(m).stem: m for m in z.namelist()
              if "DR_grading" in m and Path(m).parts[-2] in ("train", "valid") and not m.endswith(".txt")}
    jobs = []
    for r in rows:
        dest = out / r["file"]
        if not dest.exists():
            dest.write_bytes(z.read(member[Path(r["file"]).stem]))
        jobs.append({"image": r["id"], "path": dest, "patient": r["id"], "grade5": E.DDR_LEVEL[r["dr_category"]], "quality_ok": 1})
    workers = int(os.environ.get("EVAL_WORKERS", 4))
    with get_context("spawn").Pool(workers, E._worker, (max(1, (os.cpu_count() or 4) // workers),)) as pool:
        res = pool.map(E._score_row, jobs, chunksize=4)
    dest = POOL if n >= 1200 else POOL.with_name("site_ddr_pool_trial.json")
    dest.write_text(json.dumps({"model_version": E.inf._load()[1]["version"], "per_image": res}))
    print(len(res), "scored ->", dest)


def arrays(path):
    d = json.loads(Path(path).read_text())
    rows = [r for r in d["per_image"] if r["grade5"] >= 0]
    return (d["model_version"], np.array([r["probs"][2] + r["probs"][3] for r in rows]),
            np.array([r["grade5"] >= 2 for r in rows]), np.array([r["gradable"] for r in rows]),
            np.array([r["patient"] for r in rows]))


def site(calib, test):
    (va, pa, ya, oka, ga), (vb, pb, yb, okb, _) = arrays(calib), arrays(test)
    if va.removesuffix("-t053") != vb.removesuffix("-t053"):  # -t053 is the same weights with another cut-off
        raise SystemExit(f"different models: {va} / {vb}")
    res = {"model": va.removesuffix("-t053")}
    ids = np.unique(ga)
    members = [np.flatnonzero(ga == g) for g in ids]
    for name, ma, mb in (("accepted", oka, okb), ("all_graded", oka | True, okb | True)):
        p, y = pb[mb], yb[mb]
        s, c = sens_spec(p, y, CURRENT_THR)
        block = {"test_images": int(mb.sum()), "test_referable": int(y.sum()), "current_0.53": {"sens": s, "spec": c}}
        for target in TARGETS:
            for n in SIZES:
                if n > len(pa) // 2:
                    continue
                rng, got = np.random.default_rng(0), []
                for _ in range(DRAWS):
                    idx = np.concatenate([members[i] for i in rng.permutation(len(ids))[:n]])[:n]
                    idx = idx[ma[idx]]
                    t = cutoff(pa[idx], ya[idx], target)
                    if t is not None:
                        got.append((t, *sens_spec(p, y, t)))
                q = np.percentile(np.array(got), [5, 50, 95], axis=0)
                block[f"target{target:.2f}_n{n}"] = {k: q[:, i].round(3).tolist() for i, k in enumerate(("cutoff", "sens", "spec"))}
        res[name] = block
    return res


def report():
    res = {"columns": "5th, 50th, 95th percentile over 1000 random labelled samples",
           "ddr": site(POOL, REPORTS / "external_ddr_test.json"),
           "deepdrid": site(REPORTS / "external_deepdrid_regular-fundus-validation.json",
                            REPORTS / "external_deepdrid_online-challenge1-2-evaluation.json")}
    d, k = res["ddr"]["accepted"]["target0.85_n200"], res["deepdrid"]["accepted"]
    res["works"] = bool(d["sens"][1] >= 0.80 and d["spec"][1] >= 0.70
                        and k["target0.85_n200"]["sens"][1] > k["current_0.53"]["sens"])
    (REPORTS / "site_threshold.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


def check():
    p, y = np.arange(20) / 20, np.arange(20) >= 10
    for target in TARGETS:
        t = cutoff(p, y, target)
        assert sens_spec(p, y, t)[0] >= target and sens_spec(p, y, t + 0.05)[0] < target


if __name__ == "__main__":
    check()
    if sys.argv[1:2] == ["score"]:
        score(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1200)
    elif sys.argv[1:] == ["report"]:
        report()
    else:
        raise SystemExit(__doc__)
