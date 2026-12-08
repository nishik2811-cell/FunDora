"""Fundus preprocessing shared by training and serving. Keep this file dependency-light:
backend/app/inference imports it, so train and serve use one transform.

PREPROCESS_VERSION must change whenever behaviour here changes.
"""
from dataclasses import dataclass

import cv2
import numpy as np

PREPROCESS_VERSION = "fundus-crop-v1"
INPUT_SIZE = 384
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)  # ImageNet, backbone is ImageNet-pretrained
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


@dataclass
class RetinaGeometry:
    cx: float
    cy: float
    r: float
    coverage: float  # fraction of the image that is retina


def retina_mask(rgb: np.ndarray, thresh: int = 20) -> np.ndarray:
    """Binary mask of the illuminated fundus disc (largest bright blob on the red channel)."""
    red = cv2.GaussianBlur(rgb[..., 0], (5, 5), 0)
    m = (red > thresh).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, 8)
    if n <= 1:
        return np.zeros(rgb.shape[:2], bool)
    big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    m = (lab == big).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    return m.astype(bool)


def geometry(mask: np.ndarray) -> RetinaGeometry:
    ys, xs = np.nonzero(mask)
    if xs.size == 0:
        h, w = mask.shape
        return RetinaGeometry(w / 2, h / 2, min(h, w) / 2, 0.0)
    # Radius from area is robust to the flat top/bottom edges some cameras clip.
    r = max(xs.max() - xs.min(), ys.max() - ys.min()) / 2
    return RetinaGeometry(float((xs.max() + xs.min()) / 2), float((ys.max() + ys.min()) / 2), float(r), float(mask.mean()))


def sanitize(rgb: np.ndarray) -> np.ndarray:
    """Black out everything outside the retina disc. Removes burned-in camera text
    (patient ID, eye, timestamp) and stops the model shortcutting on it."""
    m = retina_mask(rgb)
    out = rgb.copy()
    out[~m] = 0
    return out


def crop_square(rgb: np.ndarray, g: RetinaGeometry) -> tuple[np.ndarray, tuple[int, int, int]]:
    """Square crop around the retina, zero-padded. Returns crop and (x0, y0, side) in source pixels."""
    side = int(round(2 * g.r * 1.02))
    if side < 8:  # no usable retina found: fall back to the whole image, never a zero-size crop
        h, w = rgb.shape[:2]
        side, g = max(h, w), RetinaGeometry(w / 2, h / 2, max(h, w) / 2, g.coverage)
    x0, y0 = int(round(g.cx - side / 2)), int(round(g.cy - side / 2))
    h, w = rgb.shape[:2]
    canvas = np.zeros((side, side, 3), rgb.dtype)
    sx0, sy0, sx1, sy1 = max(x0, 0), max(y0, 0), min(x0 + side, w), min(y0 + side, h)
    canvas[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = rgb[sy0:sy1, sx0:sx1]
    return canvas, (x0, y0, side)


def prepare(rgb: np.ndarray, size: int = INPUT_SIZE) -> tuple[np.ndarray, tuple[int, int, int], RetinaGeometry]:
    """RGB uint8 HxWx3 -> float32 CHW normalised tensor data, crop box, geometry."""
    m = retina_mask(rgb)
    g = geometry(m)
    clean = rgb.copy()
    clean[~m] = 0
    crop, box = crop_square(clean, g)
    # Same resize as training (ml/finetune.py: PIL bicubic on the uint8 crop). Train/serve parity matters here.
    from PIL import Image
    x = np.asarray(Image.fromarray(crop).resize((size, size), Image.BICUBIC)).astype(np.float32) / 255.0
    x = (x - MEAN) / STD
    return x.transpose(2, 0, 1).copy(), box, g


def uncrop(map_: np.ndarray, box: tuple[int, int, int], shape: tuple[int, int]) -> np.ndarray:
    """Map a square map in crop space back onto the original HxW image (zeros outside)."""
    x0, y0, side = box
    h, w = shape
    big = cv2.resize(map_.astype(np.float32), (side, side), interpolation=cv2.INTER_LINEAR)
    out = np.zeros((h, w), np.float32)
    sx0, sy0, sx1, sy1 = max(x0, 0), max(y0, 0), min(x0 + side, w), min(y0 + side, h)
    out[sy0:sy1, sx0:sx1] = big[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0]
    return out


def quality_metrics(rgb: np.ndarray) -> dict:
    """Deterministic image measurements (inside the retina only). Thresholds live with the model."""
    m = retina_mask(rgb)
    g = geometry(m)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    inner = cv2.erode(m.astype(np.uint8), np.ones((25, 25), np.uint8)).astype(bool)
    if inner.sum() < 100:
        return {"coverage": g.coverage, "sharpness": 0.0, "brightness": 0.0, "overexposed": 0.0, "red_ratio": 0.0}
    # Normalise sharpness by image scale so different resolutions compare.
    scale = 512.0 / max(rgb.shape[:2])
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    small_inner = cv2.resize(inner.astype(np.uint8), small.shape[::-1], interpolation=cv2.INTER_NEAREST).astype(bool)
    lap = cv2.Laplacian(small, cv2.CV_32F)
    px = rgb[inner].astype(np.float32)
    return {
        "coverage": g.coverage,
        "sharpness": float(lap[small_inner].var()),
        "brightness": float(gray[inner].mean()),
        "overexposed": float((gray[inner] > 245).mean()),
        "red_ratio": float(px[:, 0].mean() / (px.sum(1).mean() + 1e-6)),  # fundus images are red-dominant
    }
