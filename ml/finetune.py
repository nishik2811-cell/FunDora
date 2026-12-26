"""Fine-tune a pretrained CNN (multi-head) with nested patient-grouped CV, or train the final model.

Heads: grade (no_dr | mild | moderate | severe_pdr), dme (yes/no), gradable (yes/no).
Derived: p(referable) = p(moderate) + p(severe_pdr); p(any DR) = 1 - p(no_dr).

Per outer fold: an inner grouped validation split (patients disjoint from the training patients) drives early
stopping, temperature scaling and thresholds. Outer-fold predictions are the only ones reported.

Usage:
  python ml/finetune.py cv    <timm-name> [--size 384] [--epochs 25]
  python ml/finetune.py final <timm-name> [--size 384] [--epochs N]   # trains on all data, writes ml/models/
"""
import argparse
import hashlib
import csv
import json
import os
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import timm
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
from torchvision.transforms import v2

from cv import GRADE4, GRADE5, binary_metrics, ece, folds  # shared metric code
from preprocess import INPUT_SIZE, MEAN, PREPROCESS_VERSION, STD, crop_square, geometry, retina_mask

ROOT = Path(__file__).parent
GRADES = ["no_dr", "mild", "moderate", "severe_pdr"]
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
if not os.environ.get("OMP_NUM_THREADS"):  # respect an explicit thread limit, else use the cores
    torch.set_num_threads(min(16, os.cpu_count() or 1))


def seed_all(s):
    np.random.seed(s)
    torch.manual_seed(s)


def _prep(args):
    path, size = args
    rgb = np.asarray(Image.open(path).convert("RGB"))
    m = retina_mask(rgb)
    clean = rgb.copy()
    clean[~m] = 0
    crop, _ = crop_square(clean, geometry(m))
    return np.asarray(Image.fromarray(crop).resize((size, size), Image.BICUBIC)).transpose(2, 0, 1)


def load(data: Path, size: int, x=None):
    """Decode + retina-crop every image (parallel across CPU cores; external sets have thousands of images), into `x` if given."""
    from multiprocessing import Pool
    rows = list(csv.DictReader(open(data / "labels.csv")))
    jobs = [(data / "images" / r["file"], size) for r in rows]
    if x is None:
        x = torch.empty((len(jobs), 3, size, size), dtype=torch.uint8)
    assert len(x) == len(jobs)  # filled in place: thousands of images, one copy
    if len(jobs) > 500:
        with Pool(12) as pool:
            for i, im in enumerate(pool.imap(_prep, jobs, chunksize=32)):
                x[i] = torch.from_numpy(im.copy())
    else:
        for i, j in enumerate(jobs):
            x[i] = torch.from_numpy(_prep(j).copy())
    grade = torch.tensor([GRADES.index(GRADE4[r["dr_category"]]) if r["dr_category"] in GRADE5 else -1 for r in rows])
    dme = torch.tensor([{"Yes": 1, "No": 0}.get(r["macular_edema"], -1) for r in rows])
    # Gradability: 0/1 where known, -1 (masked from the loss) for external images that carry no quality label
    # (e.g. APTOS: graded images are not evidence that capture quality was judged).
    gradable = torch.tensor([0 if r["dr_category"] == "Ungradable" else
                             (-1 if r.get("source") and not r.get("image_quality") else 1) for r in rows])
    return rows, x, grade, dme, gradable


def add_external(extra: str, size: int, x, *labels):
    """Append comma-separated external dataset dirs after our own images."""
    dirs = [Path(e) for e in extra.split(",")]
    at = len(x)
    sizes = [len(list(csv.DictReader(open(d / "labels.csv")))) for d in dirs]
    total = at + sum(sizes)
    own, x = x, torch.empty((total, *x.shape[1:]), dtype=torch.uint8)
    x[:at] = own
    for d, k in zip(dirs, sizes):  # straight into its place, so memory never holds a set twice
        _, _, *more = load(d, size, x[at:at + k])
        at += k
        labels = [torch.cat([a, b]) for a, b in zip(labels, more)]
    assert at == total == len(labels[0])
    return x, *labels


import importlib.util as _ilu  # noqa: E402

_spec = _ilu.spec_from_file_location("dr_net", ROOT.parent / "backend" / "app" / "inference" / "net.py")
_net = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_net)
Net = _net.Net
assert _net.GRADES == GRADES


AUG = v2.Compose([
    v2.RandomHorizontalFlip(), v2.RandomVerticalFlip(),
    v2.RandomAffine(degrees=180, scale=(0.95, 1.08)),  # fundus has no canonical rotation after L/R mirroring
    v2.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.1, hue=0.02),
])
NORM_MEAN = torch.tensor(MEAN).view(1, 3, 1, 1)
NORM_STD = torch.tensor(STD).view(1, 3, 1, 1)


def to_input(x_uint8, train):
    x = x_uint8.float() / 255.0
    if train:
        x = torch.stack([AUG(i) for i in x])
    return ((x - NORM_MEAN) / NORM_STD).contiguous(memory_format=torch.channels_last)


def batches(x, perm, bs):
    """Augmented batches in order, prepared a few steps ahead by a single thread so the GPU doesn't wait. One thread draws the
    random numbers in the same order as preparing them in the loop, so the batches are identical."""
    idx = [b for b in (perm[i:i + bs] for i in range(0, len(perm), bs)) if len(b) > 1]
    with ThreadPoolExecutor(1) as pool:
        jobs = deque()
        for b in idx:
            jobs.append((b, pool.submit(lambda b: to_input(x[b], True), b)))
            if len(jobs) > 3:
                b0, j = jobs.popleft()
                yield b0, j.result()
        for b0, j in jobs:
            yield b0, j.result()


def losses(out, grade, dme, gradable, w_grade):
    lg, ld, lq = out
    m = gradable >= 0
    loss = F.binary_cross_entropy_with_logits(lq[m], gradable[m].float()) if m.any() else lq.sum() * 0
    m = grade >= 0
    if m.any():
        loss = loss + F.cross_entropy(lg[m], grade[m], weight=w_grade, label_smoothing=0.05)
    m = dme >= 0
    if m.any():
        loss = loss + 0.5 * F.binary_cross_entropy_with_logits(ld[m], dme[m].float())
    return loss


AMP = torch.autocast("cuda", dtype=torch.bfloat16) if DEVICE == "cuda" else torch.autocast("cpu", enabled=False)


@torch.no_grad()
def predict(model, x, bs=None):
    bs = bs or (8 if getattr(model, "is_vit", False) else 32)
    model.eval()
    outs = []
    for i in range(0, len(x), bs):
        xi = to_input(x[i:i + bs], False).to(DEVICE)
        with AMP:
            a, b = model(xi), model(torch.flip(xi, dims=[3]))  # flip TTA
        outs.append([((p.float() + q.float()) / 2).cpu() for p, q in zip(a, b)])
    return [torch.cat([o[k] for o in outs]) for k in range(3)]


def mean_out(outs):
    """Average raw head outputs of several models (a seed ensemble)."""
    return [torch.stack([o[k] for o in outs]).mean(0) for k in range(3)]


def train(name, x, grade, dme, gradable, tr, va, epochs, seed, log, lr=2e-4, bs=16):
    """Train on indices tr; early-stop on va if given. Returns model, best epoch."""
    seed_all(seed)
    model = Net(name).to(DEVICE).to(memory_format=torch.channels_last)
    if getattr(model, "is_vit", False):  # ViT-L on 8 GB: recompute activations in backward instead of storing them
        model.backbone.set_grad_checkpointing(True)
    g = grade[tr][grade[tr] >= 0]
    cnt = torch.bincount(g, minlength=len(GRADES)).float().clamp(min=1)
    w_grade = (cnt.sum() / cnt / len(GRADES)).sqrt().to(DEVICE)  # sqrt-balanced: rare classes help, don't dominate
    opt = torch.optim.AdamW([
        {"params": model.backbone.parameters(), "lr": lr},
        {"params": [p for n, p in model.named_parameters() if not n.startswith("backbone")], "lr": 1e-3},
    ], weight_decay=1e-2)
    steps = epochs * int(np.ceil(len(tr) / bs))
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=[lr, 1e-3], total_steps=steps, pct_start=0.15)
    best, best_ep, best_state, patience = 1e9, epochs, None, 0
    for ep in range(epochs):
        model.train()
        perm = np.random.permutation(tr)
        for b, xb in batches(x, perm, bs):
            with AMP:
                out = model(xb.to(DEVICE))
            out = [o.float() for o in out]
            loss = losses(out, grade[b].to(DEVICE), dme[b].to(DEVICE), gradable[b].to(DEVICE), w_grade)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
        if va is not None:
            out = predict(model, x[va])
            vl = losses(out, grade[va], dme[va], gradable[va], w_grade.cpu()).item()
            log(f"  ep {ep+1:2d} val_loss {vl:.4f}")
            if vl < best - 1e-4:
                best, best_ep, patience = vl, ep + 1, 0
                best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            else:
                patience += 1
                if patience >= 6:
                    break
    if best_state is not None:
        model.load_state_dict(best_state)
    return model, best_ep


def fit_temperature(logits, y, multi):
    """Single temperature minimising NLL on held-out (inner) data."""
    t = torch.zeros(1, requires_grad=True)
    opt = torch.optim.LBFGS([t], lr=0.1, max_iter=100)

    def closure():
        opt.zero_grad()
        T = t.exp()
        loss = F.cross_entropy(logits / T, y) if multi else F.binary_cross_entropy_with_logits(logits / T, y.float())
        loss.backward()
        return loss
    opt.step(closure)
    return float(t.exp().clamp(0.25, 10))


def calibrate(out, grade, dme, gradable):
    lg, ld, lq = out
    cal = {}
    m = grade >= 0
    cal["T_grade"] = fit_temperature(lg[m], grade[m], True) if m.sum() > 5 else 1.0
    m = dme >= 0
    cal["T_dme"] = fit_temperature(ld[m], dme[m], False) if m.sum() > 5 else 1.0
    cal["T_gradable"] = fit_temperature(lq, gradable, False)
    p = derived(out, cal)
    ts = np.linspace(0.05, 0.95, 91)
    g = grade.numpy()
    mr = g >= 0
    yr = (g[mr] >= 2).astype(int)
    pr = p["referable"][mr]
    ok = [t for t in ts if ((pr >= t) & (yr == 1)).sum() / max(1, yr.sum()) >= 0.90]
    cal["thr_referable"] = float(max(ok)) if ok else 0.5  # screening: keep sensitivity >= 0.90 on inner data
    md = dme.numpy() >= 0
    yd = dme.numpy()[md]
    cal["thr_dme"] = float(max(ts, key=lambda t: f1_score_np(yd, p["dme"][md] >= t)))
    yq = gradable.numpy()
    cal["thr_gradable"] = float(max(ts, key=lambda t: f1_score_np(1 - yq, p["gradable"] < t)))  # F1 on *ungradable*
    return cal


def f1_score_np(y, yh):
    tp = int(((yh == 1) & (y == 1)).sum())
    fp = int(((yh == 1) & (y == 0)).sum())
    fn = int(((yh == 0) & (y == 1)).sum())
    return 2 * tp / max(1, 2 * tp + fp + fn)


def derived(out, cal):
    lg, ld, lq = out
    pg = torch.softmax(lg / cal["T_grade"], 1).numpy()
    return {
        "grade_probs": pg,
        "referable": pg[:, 2] + pg[:, 3],
        "any_dr": 1 - pg[:, 0],
        "dme": torch.sigmoid(ld / cal["T_dme"]).numpy(),
        "gradable": torch.sigmoid(lq / cal["T_gradable"]).numpy(),
    }


def run_cv(name, size, epochs, data, seeds=1, tag=None, extra=None, save=False, lr=2e-4, bs=16, resume=False):
    """Nested grouped CV. With seeds>1 each fold trains several models and evaluates their averaged outputs
    (the ensemble that would be served). `extra` = a decoded external dataset (same labels.csv layout) that is
    appended to the *training* part of every fold only: never to inner validation or the outer test fold.
    `resume` reuses the fold models already in the run folder. Every model is seeded on its own, so the rest train as
    they would have; pass the same settings as the interrupted run."""
    tag = tag or f"{name}_{size}" + (f"_s{seeds}" if seeds > 1 else "") + ("_x" + "+".join(Path(e).name for e in extra.split(",")) if extra else "")
    rows, x, grade, dme, gradable = load(data, size)
    n = len(rows)
    ids = np.array([r["id"] for r in rows])
    strat = np.where(grade.numpy() >= 2, 1, np.where(grade.numpy() >= 0, 0, 2))  # non-ref / ref / ungradable
    if extra:  # one or more external dataset dirs, comma-separated
        x, grade, dme, gradable = add_external(extra, size, x, grade, dme, gradable)
        extra_idx = np.arange(n, len(x))
    else:
        extra_idx = np.arange(0)
    save_dir = ROOT / "runs" / f"cv_{tag}"
    if save:
        save_dir.mkdir(parents=True, exist_ok=True)
    ep_path = save_dir / "epochs.json"  # best epoch of each saved model
    ep_done = json.loads(ep_path.read_text()) if resume else {}
    logf = open(ROOT / "runs" / f"finetune_{tag}.log", "a" if resume else "w")

    def log(s):
        print(s, flush=True)
        logf.write(s + "\n")
        logf.flush()

    P = {k: np.zeros(n) for k in ["referable", "any_dr", "dme", "gradable"]}
    PG = np.zeros((n, len(GRADES)))
    TH = {k: np.zeros(n) for k in ["thr_referable", "thr_dme", "thr_gradable"]}
    fold_info = []
    t0 = time.time()
    for k, (tr, te) in enumerate(folds(strat, ids)):
        inner_tr, inner_va = folds(strat[tr], ids[tr], k=5, seed=7)[0]
        itr, iva = tr[inner_tr], tr[inner_va]
        itr = np.concatenate([itr, extra_idx])
        log(f"fold {k}: train {len(itr)} ({len(extra_idx)} external) / inner-val {len(iva)} / test {len(te)}")
        va_outs, te_outs, eps = [], [], []
        for s_ in range(seeds):
            key = f"fold{k}_seed{s_}"
            reuse = key in ep_done
            if reuse:
                model, ep = Net(name).to(DEVICE).to(memory_format=torch.channels_last), ep_done[key]
                model.load_state_dict(torch.load(save_dir / f"{key}.pt", map_location=DEVICE, weights_only=True))
                log(f"  {key}: reusing saved model (best epoch {ep})")
            else:
                model, ep = train(name, x, grade, dme, gradable, itr, iva, epochs, seed=k * 100 + s_, log=log, lr=lr, bs=bs)
            va_outs.append(predict(model, x[iva]))
            te_outs.append(predict(model, x[te]))
            eps.append(ep)
            if save and not reuse:
                torch.save(model.state_dict(), save_dir / f"{key}.pt")
                ep_done[key] = ep
                ep_path.write_text(json.dumps(ep_done))  # written after the weights, so a listed model is complete
            del model
            torch.cuda.empty_cache() if DEVICE == "cuda" else None
        ep = int(np.median(eps))
        cal = calibrate(mean_out(va_outs), grade[iva], dme[iva], gradable[iva])
        if save:
            json.dump({"fold": k, "seeds": seeds, "calibration": cal}, open(save_dir / f"fold{k}.json", "w"), indent=1)
        p = derived(mean_out(te_outs), cal)
        for key in P:
            P[key][te] = p[key]
        PG[te] = p["grade_probs"]
        for key in TH:
            TH[key][te] = cal[key]
        fold_info.append({"best_epoch": ep, **cal})
        log(f"fold {k} done: best_epoch {ep}, cal {cal}, elapsed {time.time()-t0:.0f}s")

    res = {"model": name, "size": size, "tag": tag, "seeds": seeds, "extra": str(extra) if extra else None,
           "external_train_images": int(len(extra_idx)), "lr": lr, "batch": bs,
           "preprocess": PREPROCESS_VERSION, "device": DEVICE, "folds": fold_info}
    g, dme, gradable = grade.numpy()[:n], dme[:n], gradable[:n]  # metrics on our patients only
    mg = g >= 0
    for key, lab, mask in [
        ("referable", (g >= 2).astype(int), mg), ("any_dr", (g >= 1).astype(int), mg),
        ("dme", dme.numpy(), dme.numpy() >= 0),
    ]:
        thr = TH["thr_referable"] if key == "referable" else (TH["thr_dme"] if key == "dme" else np.full(n, 0.5))
        y, p, t = lab[mask], P[key][mask], thr[mask]
        r = binary_metrics(y, p, 0.5)
        r.update({kk: v for kk, v in binary_metrics(y, (p >= t).astype(float), 0.5).items() if kk not in ("auc", "brier", "ece")})
        res[key] = r
    yq = 1 - gradable.numpy()  # positive = ungradable
    pq = 1 - P["gradable"]
    r = binary_metrics(yq, pq, 0.5)
    r.update({kk: v for kk, v in binary_metrics(yq, ((P["gradable"] < TH["thr_gradable"])).astype(float), 0.5).items() if kk not in ("auc", "brier", "ece")})
    res["ungradable"] = r
    from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, f1_score
    y, pred = g[mg], PG[mg].argmax(1)
    res["grade4"] = {
        "labels": GRADES, "support": np.bincount(y, minlength=4).tolist(),
        "accuracy": accuracy_score(y, pred), "macro_f1": f1_score(y, pred, average="macro", zero_division=0),
        "weighted_f1": f1_score(y, pred, average="weighted", zero_division=0),
        "qwk": cohen_kappa_score(y, pred, weights="quadratic"),
        "per_class_f1": dict(zip(GRADES, f1_score(y, pred, labels=range(4), average=None, zero_division=0).round(3).tolist())),
        "confusion": confusion_matrix(y, pred, labels=range(4)).tolist(),
        "ece_top1": ece((pred == y).astype(int), PG[mg].max(1)),
    }
    res["oof"] = {"referable": P["referable"].round(4).tolist(), "grade_probs": PG.round(4).tolist(),
                  "dme": P["dme"].round(4).tolist(), "gradable": P["gradable"].round(4).tolist()}
    json.dump(res, open(ROOT / "reports" / f"finetune_{tag}.json", "w"), indent=1, default=float)
    r = res
    line = (f"| ft:{tag} | {r['referable']['auc']:.3f} | {r['referable']['f1']:.3f} | {r['referable']['sensitivity']:.2f}/{r['referable']['specificity']:.2f} "
            f"| {r['any_dr']['auc']:.3f} | {r['dme']['auc']:.3f} | {r['dme']['f1']:.3f} | {r['ungradable']['auc']:.3f} "
            f"| {r['grade4']['weighted_f1']:.3f} | {r['grade4']['macro_f1']:.3f} | {r['grade4']['qwk']:.3f} |")
    log(line)
    with open(ROOT / "reports" / "cv_summary.md", "a") as f:
        f.write(line + "\n")


def run_final(name, size, epochs, data):
    """Train on all images for a fixed epoch count (median best epoch from CV). Calibration constants
    are the median of the per-fold inner-validation fits; that is documented as *transferred*, not
    independently validated for this checkpoint."""
    cvres = json.load(open(ROOT / "reports" / f"finetune_{name}_{size}.json"))
    fi = cvres["folds"]
    ep = epochs or int(np.median([f["best_epoch"] for f in fi]))
    cal = {k: float(np.median([f[k] for f in fi])) for k in fi[0] if k != "best_epoch"}
    rows, x, grade, dme, gradable = load(data, size)
    model, _ = train(name, x, grade, dme, gradable, np.arange(len(rows)), None, ep, seed=0, log=print)
    out = ROOT / "models"
    out.mkdir(exist_ok=True)
    # Version = backbone-size-date-<weights hash>, so two training runs never share a version string in the audit trail.
    tmp = out / "_training.pt"
    torch.save(model.state_dict(), tmp)
    digest = hashlib.sha256(tmp.read_bytes()).hexdigest()[:8]
    version = f"{name.split('.')[0]}-{size}-{time.strftime('%Y%m%d')}-{digest}"
    tmp.rename(out / f"{version}.pt")
    meta = {
        "version": version, "backbone": name, "input_size": size, "preprocess_version": PREPROCESS_VERSION,
        "grades": GRADES, "grade_definitions": {
            "no_dr": "No DR", "mild": "Mild NPDR", "moderate": "Moderate NPDR",
            "severe_pdr": "Severe NPDR or proliferative DR (merged: 7 training images combined)"},
        "epochs": ep, "calibration": cal,
        "calibration_status": "temperatures/thresholds transferred from inner-validation fits of CV fold models "
                              "(median); not independently validated on this all-data checkpoint",
        "cv_metrics": {k: {kk: vv for kk, vv in v.items() if kk not in ("oof",)} for k, v in cvres.items()
                       if k in ("referable", "any_dr", "dme", "ungradable", "grade4")},
        "trained_on": "dr-training-dataset.parquet (204 images, 146 patients)",
    }
    json.dump(meta, open(out / f"{version}.json", "w"), indent=1, default=float)
    (out / "CURRENT").write_text(version + "\n")
    print("saved", version)


def run_export(tag, data_note):
    """Package the saved CV fold models of run `tag` as the served ensemble. Each member keeps the calibration
    fitted on its own fold's inner validation set, so the reported CV metrics describe these exact models
    (the served ensemble averages them, which in expectation is at least as good as one fold model)."""
    src = ROOT / "runs" / f"cv_{tag}"
    cvres = json.load(open(ROOT / "reports" / f"finetune_{tag}.json"))
    members = []
    h = hashlib.sha256()
    for fj in sorted(src.glob("fold*.json")):
        info = json.loads(fj.read_text())
        for pt in sorted(src.glob(f"fold{info['fold']}_seed*.pt")):
            h.update(pt.read_bytes())
            members.append({"file": pt.name, "fold": info["fold"], "calibration": info["calibration"]})
    if not members:
        raise SystemExit(f"no saved fold models in {src} (run cv with --save)")
    version = f"{cvres['model'].split('.')[0]}-{cvres['size']}-ens{len(members)}-{time.strftime('%Y%m%d')}-{h.hexdigest()[:8]}"
    out = ROOT / "models" / version
    out.mkdir(parents=True)
    for m in members:
        (out / m["file"]).write_bytes((src / m["file"]).read_bytes())
    thr = {k: float(np.median([m["calibration"][k] for m in members])) for k in ("thr_referable", "thr_dme", "thr_gradable")}
    meta = {
        "version": version, "backbone": cvres["model"], "input_size": cvres["size"], "preprocess_version": PREPROCESS_VERSION,
        "grades": GRADES, "grade_definitions": {
            "no_dr": "No DR", "mild": "Mild NPDR", "moderate": "Moderate NPDR",
            "severe_pdr": "Severe NPDR or proliferative DR (merged: few training images)"},
        "members": members, "calibration": {**thr, "T_grade": 1.0, "T_dme": 1.0, "T_gradable": 1.0},
        "calibration_status": "ensemble of the cross-validation fold models; each member uses temperatures fitted on its "
                              "own fold's inner validation patients, thresholds are the median across folds",
        "cv_metrics": {k: {kk: vv for kk, vv in v.items() if kk != "oof"} for k, v in cvres.items()
                       if k in ("referable", "any_dr", "dme", "ungradable", "grade4")},
        "cv_tag": tag, "trained_on": data_note,
    }
    json.dump(meta, open(out / "meta.json", "w"), indent=1, default=float)
    print("exported", version, "(not activated; write the version to models/CURRENT to serve it)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["cv", "final", "export"])
    ap.add_argument("name", help="timm backbone (cv/final) or run tag (export)")
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--tag")
    ap.add_argument("--extra", help="decoded external dataset dir, training folds only")
    ap.add_argument("--save", action="store_true", help="keep fold models for export")
    ap.add_argument("--resume", action="store_true", help="continue an interrupted --save run (same settings)")
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--bs", type=int, default=16)
    ap.add_argument("--note", default="dr-training-dataset.parquet (204 images, 146 patients)")
    ap.add_argument("--size", type=int, default=INPUT_SIZE)
    ap.add_argument("--epochs", type=int, default=0)
    ap.add_argument("--data", default=str(ROOT / "data"))
    a = ap.parse_args()
    if a.mode == "cv":
        run_cv(a.name, a.size, a.epochs or 25, Path(a.data), a.seeds, a.tag, a.extra, a.save, a.lr, a.bs, a.resume)
    elif a.mode == "export":
        run_export(a.name, a.note)
    else:
        run_final(a.name, a.size, a.epochs, Path(a.data))
