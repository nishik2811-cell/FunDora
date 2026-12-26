"""Inference adapter.

Public API:
    sanitize_image(png) -> png            mask everything outside the retina (burned-in camera text)
    assess_quality(png) -> Quality        deterministic checks + learned gradability when a model is loaded
    classify(png) -> Prediction           CNN grade / referable / DME + uncertainty (raises if ungradable)
    explain(png, target) -> Explanation   gradient Grad-CAM, aligned pixel-for-pixel with the input PNG
    analyze(png, with_cam=True) -> AnalysisResult   all of the above in one call
    model_info() -> dict
Errors: ModelUnavailable (no/invalid artifact), InferenceFailed (anything else at inference time).

Never returns a fabricated prediction: with no model artifact, model_info()["ready"] is False and
classify/explain/analyze raise ModelUnavailable.
"""
from __future__ import annotations

import io
import json
import os
import threading
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image
from pydantic import BaseModel

from . import preprocess as pp

QUALITY_METHOD = "heuristic-v1+learned"
# Serving-code version, recorded with every prediction. v2 (2026-11-18): bicubic resize identical to training and
# per-fold logit aggregation identical to cross-validation, plus the generic `low_quality` issue. Predictions stored
# under v1 used INTER_AREA resize and per-member probability averaging.
PIPELINE_VERSION = "fundora-serve-2"
Issue = Literal["blur", "too_dark", "overexposed", "low_retina_coverage", "not_fundus", "low_quality"]

# Deterministic quality thresholds. Chosen from ml/reports/dataset_report.md distributions; documented in docs/ml.md.
MIN_COVERAGE = 0.15      # retina disc must occupy >=15% of the frame (training images: 0.37)
MIN_RED_RATIO = 0.40     # fundus photos are red-dominant (training min 0.448)
MIN_BRIGHTNESS = 45      # mean gray inside retina (training min 68)
MAX_OVEREXPOSED = 0.10   # fraction of retina pixels >245
MIN_SHARPNESS = 15.0     # Laplacian variance; only catches severe blur (training min 14.7, ungradable median 23)

# Uncertainty bands (documented in docs/ml.md). A result is "high" uncertainty if the referable probability is
# within 0.15 of the decision threshold, or the top grade has <0.5 probability, or flip-TTA views disagree.
BAND_HIGH, BAND_MOD = 0.15, 0.30
TOP_HIGH, TOP_MOD = 0.50, 0.70
FLIP_DISAGREE = 0.20
MEMBER_DISAGREE = 0.15   # std of the referable score across the ensemble's folds


class ModelUnavailable(RuntimeError):
    pass


class InferenceFailed(RuntimeError):
    pass


class Quality(BaseModel):
    gradable: bool
    score: float | None  # learned P(gradable); None when no model is loaded
    issues: list[Issue]
    method: str
    measurements: dict[str, float]


class Prediction(BaseModel):
    model_version: str
    referable_dr: bool
    referable_prob: float
    referable_threshold: float
    grade: str
    grade_probs: dict[str, float]
    dme: bool
    dme_prob: float
    uncertainty: Literal["low", "moderate", "high"]
    uncertainty_reasons: list[str]
    needs_review: bool


class Explanation(BaseModel):
    method: str
    target: str
    cam_png: bytes | None
    unavailable_reason: str | None = None


class AnalysisResult(BaseModel):
    model_version: str
    preprocess_version: str
    pipeline_version: str = PIPELINE_VERSION
    quality: Quality
    referable_dr: bool | None = None
    referable_prob: float | None = None
    grade: str | None = None
    grade_probs: dict[str, float] | None = None
    dme: bool | None = None
    dme_prob: float | None = None
    uncertainty: Literal["low", "moderate", "high"] | None = None
    uncertainty_reasons: list[str] = []
    needs_review: bool
    cam_png: bytes | None = None
    cam_method: str | None = None
    cam_target: str | None = None
    cam_unavailable_reason: str | None = None


# ---------- image I/O ----------

def _decode(png: bytes) -> np.ndarray:
    try:
        with Image.open(io.BytesIO(png)) as im:
            return np.asarray(im.convert("RGB"))
    except Exception as e:
        raise InferenceFailed(f"undecodable image: {type(e).__name__}") from e


def _encode(arr: np.ndarray, mode: str) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr, mode).save(buf, format="PNG")
    return buf.getvalue()


def sanitize_image(png: bytes) -> bytes:
    """RGB PNG, same dimensions, everything outside the retina disc zeroed. Masking, not a de-identification
    guarantee: text drawn over the retina itself is not removed."""
    return _encode(pp.sanitize(_decode(png)), "RGB")


# ---------- model loading ----------

def _model_dir() -> Path:
    return Path(os.environ.get("DR_MODEL_DIR", Path(__file__).resolve().parents[3] / "ml" / "models"))


_lock = threading.Lock()  # ponytail: one global lock around the model; per-request copies if throughput matters


@lru_cache(maxsize=1)
def _load():
    """Returns (members, meta) or raises ModelUnavailable; members = [(model, calibration)]. Cached per process.

    Two artifact layouts: a single model (`<version>.json` + `<version>.pt`) or an ensemble directory
    (`<version>/meta.json` + one state dict per member, each with its own calibration). DR_MODEL_VERSION overrides
    models/CURRENT (used by the one-shot test evaluation)."""
    d = _model_dir()
    try:
        version = os.environ.get("DR_MODEL_VERSION") or (d / "CURRENT").read_text().strip()
        import torch

        from .net import GRADES, Net
        if (d / version / "meta.json").exists():
            meta = json.loads((d / version / "meta.json").read_text())
            files = [(d / version / m["file"], m["calibration"], m.get("fold", i)) for i, m in enumerate(meta["members"])]
        else:
            meta = json.loads((d / f"{version}.json").read_text())
            files = [(d / f"{version}.pt", meta["calibration"], 0)]
        if meta["grades"] != GRADES or meta["preprocess_version"] != pp.PREPROCESS_VERSION:
            raise ModelUnavailable("The model artifact does not match this version's grades or preprocessing.")
        import hashlib
        members = []
        meta["member_hashes"] = []
        for f, cal, fold in files:
            model = Net(meta["backbone"], pretrained=False)
            model.load_state_dict(torch.load(f, map_location="cpu", weights_only=True))
            members.append((model.eval(), cal, fold))
            meta["member_hashes"].append({"file": f.name, "fold": fold, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()})
        torch.set_num_threads(max(1, min(8, os.cpu_count() or 1)))
        return members, meta
    except ModelUnavailable:
        raise
    except FileNotFoundError as e:
        raise ModelUnavailable(f"No trained model artifact found in {d.name}/.") from e
    except Exception as e:
        raise ModelUnavailable(f"The model artifact failed to load ({type(e).__name__}).") from e


def model_info() -> dict:
    try:
        _, meta = _load()
    except ModelUnavailable as e:
        return {"ready": False, "reason": str(e), "version": None, "supported_grades": [],
                "preprocessing_version": pp.PREPROCESS_VERSION, "quality_method": "heuristic-v1"}
    cal = meta["calibration"]
    return {
        "ready": True,
        "version": meta["version"],
        "backbone": meta["backbone"],
        "input_size": meta["input_size"],
        "supported_grades": meta["grades"],
        "grade_definitions": meta["grade_definitions"],
        "preprocessing_version": meta["preprocess_version"],
        "pipeline_version": PIPELINE_VERSION,
        "quality_method": QUALITY_METHOD,
        "thresholds": {"referable": cal["thr_referable"], "dme": cal["thr_dme"], "gradable": cal["thr_gradable"],
                       "quality": {"min_coverage": MIN_COVERAGE, "min_red_ratio": MIN_RED_RATIO,
                                   "min_brightness": MIN_BRIGHTNESS, "max_overexposed": MAX_OVEREXPOSED,
                                   "min_sharpness": MIN_SHARPNESS},
                       "uncertainty": {"band_high": BAND_HIGH, "band_moderate": BAND_MOD, "top_high": TOP_HIGH,
                                       "top_moderate": TOP_MOD, "flip_disagree": FLIP_DISAGREE,
                                       "member_disagree": MEMBER_DISAGREE}},
        "calibration_status": meta["calibration_status"],
        "threshold_policy": meta.get("threshold_policy"),
        "ensemble_size": len(meta.get("members", [])) or 1,
        "members": meta.get("member_hashes", []),
        "aggregation": "per fold: mean raw logits over seeds and flip views, then that fold's temperatures; "
                       "then mean of calibrated probabilities across folds for deployment. Internal validation "
                       "scores each held-out patient using only the fold that excluded them.",
        "metrics": meta["cv_metrics"],
        "explanation_method": "grad-cam (last conv block, target = referable DR log-probability by default)",
        "trained_on": meta["trained_on"],
        "limitations": [
            f"Training sources: {meta['trained_on']}. Internal evaluation grouped the 204 hackathon images by patient.",
            *(["On outside photos at the 0.59 threshold, before quality rejection, it flagged 159/164 referable images on "
               "DeepDRiD (evaluation split) but only 306/457 on Messidor-2, so about a third were missed there. "
               "It also flagged 28/236 non-referable DeepDRiD images.",
               "Severe disease is often graded as moderate (79 of 110 severe or proliferative images on Messidor-2).",
               "The quality check lets some poor photos through: it accepted 174 of 427 poor photos on the MSHF test set.",
               "Trained partly on OIA-DDR (CC BY-NC-SA 4.0): non-commercial research use only."]
              if meta["version"] == "efficientnet_b0-384-ens15-20261225-a02e1998" else []),
            *(["At the current 0.53 threshold, stored DeepDRiD challenge scores flagged 112/164 referable images "
               "(68.3%) before quality rejection. Only 59/400 photos passed the quality check. Among those, "
               "16/29 referable images were flagged. On the validation split, 80/400 photos passed."]
              if meta["version"] == "efficientnet_b0-384-ens15-20261118-823cc532-t053" else []),
            *(["At 0.65, DeepDRiD challenge scores flagged 91/164 referable images before quality rejection. "
               "The quality check accepted 59/400 photos."]
              if meta["version"] == "efficientnet_b0-384-ens15-20261118-823cc532" else []),
            "Mild NPDR is not reliably detected (very few training examples); severe NPDR and PDR are merged into one class.",
            ("Scores average an ensemble of the cross-validation fold models, each calibrated on its own validation patients."
             if meta.get("members") else
             "Probabilities use calibration transferred from cross-validation folds, not validated on this checkpoint."),
            "Grad-CAM shows regions that influenced the model, not confirmed lesions.",
            "Not a diagnostic device. Every result is a screening aid for clinician review.",
        ],
    }


# ---------- quality ----------

def _quality(rgb: np.ndarray, model_meta=None, gradable_prob: float | None = None) -> Quality:
    m = pp.quality_metrics(rgb)
    issues: list[str] = []
    if m["coverage"] < MIN_COVERAGE or m["red_ratio"] < MIN_RED_RATIO:
        issues.append("not_fundus" if m["red_ratio"] < MIN_RED_RATIO else "low_retina_coverage")
    if m["brightness"] < MIN_BRIGHTNESS:
        issues.append("too_dark")
    if m["overexposed"] > MAX_OVEREXPOSED:
        issues.append("overexposed")
    if m["sharpness"] < MIN_SHARPNESS:
        issues.append("blur")
    learned_ok = True
    if gradable_prob is not None and model_meta is not None:
        learned_ok = gradable_prob >= model_meta["calibration"]["thr_gradable"]
        if not learned_ok and not issues:
            issues.append("low_quality")  # learned quality model; it does not say *why*, so no specific cause is claimed
    return Quality(
        gradable=not issues and learned_ok,
        score=None if gradable_prob is None else round(float(gradable_prob), 4),
        issues=issues,
        method=QUALITY_METHOD if gradable_prob is not None else "heuristic-v1",
        measurements={k: round(float(v), 4) for k, v in m.items()},
    )


def _forward(rgb: np.ndarray):
    """Runs every member on the original and mirrored view, aggregated exactly as cross-validation evaluated it:
    per fold, raw logits are averaged over that fold's seed members and both views, then the fold's temperatures are
    applied; calibrated probabilities are then averaged across folds. Returns per-fold arrays:
    grade [folds, 4], dme [folds], gradable [folds], plus per-view referable probabilities [folds, 2] for the
    mirror-consistency check, the crop box and meta."""
    import torch
    members, meta = _load()
    x, box, _ = pp.prepare(rgb, meta["input_size"])
    xt = torch.cat([torch.from_numpy(x)[None], torch.flip(torch.from_numpy(x)[None], dims=[3])])
    by_fold: dict = {}
    with _lock, torch.no_grad():
        for model, cal, fold in members:
            lg, ld, lq = (t.numpy() for t in model(xt))   # each [2 views, ...]
            by_fold.setdefault(fold, {"cal": cal, "lg": [], "ld": [], "lq": []})
            f = by_fold[fold]
            f["lg"].append(lg); f["ld"].append(ld); f["lq"].append(lq)

    def soft(z):
        e = np.exp(z - z.max(-1, keepdims=True))
        return e / e.sum(-1, keepdims=True)

    sig = lambda z: 1 / (1 + np.exp(-z))  # noqa: E731
    out = {"grade": [], "dme": [], "gradable": [], "ref_views": []}
    for f in by_fold.values():
        cal = f["cal"]
        lg, ld, lq = np.mean(f["lg"], 0), np.mean(f["ld"], 0), np.mean(f["lq"], 0)  # seed mean -> [2, ...]
        out["grade"].append(soft(lg.mean(0) / cal["T_grade"]))
        out["dme"].append(float(sig(ld.mean(0) / cal["T_dme"])))
        out["gradable"].append(float(sig(lq.mean(0) / cal["T_gradable"])))
        pv = soft(lg / cal["T_grade"])
        out["ref_views"].append(pv[:, 2] + pv[:, 3])
    return {k: np.array(v) for k, v in out.items()}, box, meta


def assess_quality(png: bytes) -> Quality:
    rgb = _decode(png)
    try:
        p, _, meta = _forward(rgb)
    except ModelUnavailable:
        return _quality(rgb)
    except Exception as e:
        raise InferenceFailed(type(e).__name__) from e
    return _quality(rgb, meta, float(p["gradable"].mean()))


def _predict(rgb: np.ndarray, quality: Quality | None = None) -> tuple[Prediction, Quality]:
    from .net import GRADES
    p, _, meta = _forward(rgb)
    cal = meta["calibration"]
    q = quality or _quality(rgb, meta, float(p["gradable"].mean()))
    if not q.gradable:
        return None, q
    pg = p["grade"].mean(0)
    pg = pg / pg.sum()
    pref = float(pg[2] + pg[3])
    pref_views = p["ref_views"].mean(0)                     # per view, averaged over folds
    fold_ref = p["grade"][:, 2] + p["grade"][:, 3]
    member_spread = float(fold_ref.std()) if len(fold_ref) > 1 else 0.0
    pdme = float(p["dme"].mean())
    thr = cal["thr_referable"]
    reasons = []
    dist, top = abs(pref - thr), float(pg.max())
    if dist < BAND_HIGH:
        reasons.append("referable probability close to the decision threshold")
    if top < TOP_HIGH:
        reasons.append("no severity grade is clearly favoured")
    if abs(pref_views[0] - pref_views[1]) > FLIP_DISAGREE:
        reasons.append("prediction changes when the image is mirrored")
    if member_spread > MEMBER_DISAGREE:
        reasons.append("the ensemble's fold models disagree with each other")
    if reasons:
        unc = "high"
    elif dist < BAND_MOD or top < TOP_MOD:
        unc = "moderate"
        reasons.append("moderate distance from decision threshold" if dist < BAND_MOD else "top grade below 70%")
    else:
        unc = "low"
    grade = GRADES[int(pg.argmax())]
    referable = pref >= thr
    # Review if: uncertain, sight-threatening class predicted, or the grade argmax and referable flag disagree.
    needs_review = unc != "low" or grade == "severe_pdr" or referable != (grade in ("moderate", "severe_pdr"))
    return Prediction(
        model_version=meta["version"], referable_dr=bool(referable), referable_prob=round(pref, 4),
        referable_threshold=thr, grade=grade, grade_probs={g: round(float(v), 6) for g, v in zip(GRADES, pg)},
        dme=bool(pdme >= cal["thr_dme"]), dme_prob=round(pdme, 4), uncertainty=unc, uncertainty_reasons=reasons,
        needs_review=bool(needs_review),
    ), q


def classify(png: bytes) -> Prediction:
    rgb = _decode(png)
    try:
        pred, q = _predict(rgb)
    except (ModelUnavailable, InferenceFailed):
        raise
    except Exception as e:
        raise InferenceFailed(type(e).__name__) from e
    if pred is None:
        raise InferenceFailed(f"image is ungradable ({', '.join(q.issues) or 'quality model'}); call assess_quality first")
    return pred


def _gradcam(rgb: np.ndarray, target: str) -> bytes:
    import cv2
    import torch

    from .net import GRADES
    if target != "referable" and target not in GRADES:
        raise InferenceFailed(f"unknown explanation target {target!r}")
    members, meta = _load()
    x, box, _ = pp.prepare(rgb, meta["input_size"])
    xt = torch.from_numpy(x)[None].requires_grad_(False)
    cams = []
    with _lock:
        for model, cal, _fold in members:  # ensemble: average each member's normalised map
            model.zero_grad(set_to_none=True)
            fmap, (lg, _, _) = model.forward_with_features(xt)
            fmap.retain_grad()
            logp = torch.log_softmax(lg / cal["T_grade"], 1)[0]
            score = torch.logsumexp(logp[2:], 0) if target == "referable" else logp[GRADES.index(target)]
            score.backward()
            w = fmap.grad.mean(dim=(2, 3), keepdim=True)
            c = torch.relu((w * fmap).sum(1))[0].detach().numpy()
            if c.max() > 0:
                cams.append(c / c.max())
    if not cams:
        raise InferenceFailed("grad-cam produced no positive evidence for this target")
    cam = np.mean(cams, axis=0)
    cam = cam / cam.max()
    heat = pp.uncrop(cam, box, rgb.shape[:2])
    heat[~pp.retina_mask(rgb)] = 0
    # RGBA heatmap: colour = intensity (perceptual 'inferno'), alpha = intensity so low values are transparent.
    colored = cv2.applyColorMap((heat * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)[..., ::-1]
    alpha = (np.clip(heat, 0, 1) ** 0.8 * 255).astype(np.uint8)
    return _encode(np.dstack([colored, alpha]), "RGBA")


def explain(png: bytes, target: str = "referable") -> Explanation:
    rgb = _decode(png)
    try:
        cam = _gradcam(rgb, target)
        return Explanation(method="grad-cam", target=target, cam_png=cam)
    except ModelUnavailable:
        raise
    except InferenceFailed as e:
        return Explanation(method="grad-cam", target=target, cam_png=None, unavailable_reason=str(e))
    except Exception as e:
        raise InferenceFailed(type(e).__name__) from e


def analyze(image_bytes: bytes, *, with_cam: bool = True) -> AnalysisResult:
    rgb = _decode(image_bytes)
    try:
        pred, q = _predict(rgb)
    except (ModelUnavailable, InferenceFailed):
        raise
    except Exception as e:
        raise InferenceFailed(type(e).__name__) from e
    _, meta = _load()
    base = dict(model_version=meta["version"], preprocess_version=pp.PREPROCESS_VERSION, quality=q)
    if pred is None:
        return AnalysisResult(**base, needs_review=True)
    res = AnalysisResult(**base, **pred.model_dump(exclude={"model_version", "referable_threshold"}))
    if with_cam:
        e = explain(image_bytes, "referable")
        res.cam_png, res.cam_method, res.cam_target, res.cam_unavailable_reason = (
            e.cam_png, e.method, e.target, e.unavailable_reason)
    return res
