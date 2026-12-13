"""Hand-crafted colour + texture features for leaf-disease classification.

Runs on any laptop CPU (no GPU / deep-learning framework needed):
  1. segment the leaf from the background using saturation/brightness
  2. colour histograms in HSV and colour moments in Lab, inside the leaf mask
  3. "symptom" fractions: yellow, brown, dark-necrotic, white-powder pixels
  4. texture: Local Binary Patterns + grey-level co-occurrence (GLCM) stats
"""
from __future__ import annotations

import numpy as np
from PIL import Image
from skimage.color import rgb2hsv, rgb2lab
from skimage.feature import graycomatrix, graycoprops, local_binary_pattern

SIZE = 128


def _load(img) -> np.ndarray:
    if not isinstance(img, Image.Image):
        img = Image.open(img)
    img = img.convert("RGB").resize((SIZE, SIZE), Image.BILINEAR)
    return np.asarray(img, dtype=np.float32) / 255.0


def leaf_mask(rgb: np.ndarray) -> np.ndarray:
    hsv = rgb2hsv(rgb)
    s, v = hsv[..., 1], hsv[..., 2]
    mask = (s > 0.18) & (v > 0.12)
    if mask.mean() < 0.08:          # very pale leaf / odd lighting: keep everything
        mask = np.ones_like(mask, dtype=bool)
    return mask


def extract(img) -> np.ndarray:
    rgb = _load(img)
    m = leaf_mask(rgb)
    hsv = rgb2hsv(rgb)
    lab = rgb2lab(rgb)
    h, s, v = hsv[..., 0][m], hsv[..., 1][m], hsv[..., 2][m]

    feats = []
    # colour histograms (normalised)
    for ch, bins in ((h, 24), (s, 12), (v, 12)):
        hist, _ = np.histogram(ch, bins=bins, range=(0, 1))
        feats.extend(hist / max(1, ch.size))
    # colour moments in Lab
    for i in range(3):
        c = lab[..., i][m]
        feats.extend([c.mean(), c.std(), ((c - c.mean()) ** 3).mean() / (c.std() ** 3 + 1e-6)])
    # symptom pixel fractions (hue in degrees)
    hd = h * 360
    n = max(1, h.size)
    green = ((hd >= 70) & (hd <= 170) & (s > 0.25)).sum() / n
    yellow = ((hd >= 40) & (hd < 70) & (s > 0.3)).sum() / n
    brown = ((hd >= 10) & (hd < 40) & (v < 0.65)).sum() / n
    dark = (v < 0.25).sum() / n
    pale = ((s < 0.25) & (v > 0.7)).sum() / n
    feats.extend([green, yellow, brown, dark, pale, m.mean()])
    # texture
    gray = (rgb2lab(rgb)[..., 0] / 100 * 255).astype(np.uint8)
    for P, R in ((8, 1), (16, 2)):
        lbp = local_binary_pattern(gray, P, R, method="uniform")
        hist, _ = np.histogram(lbp[m], bins=P + 2, range=(0, P + 2))
        feats.extend(hist / max(1, m.sum()))
    q = (gray // 32).astype(np.uint8)
    glcm = graycomatrix(q, distances=[1, 3], angles=[0, np.pi / 2], levels=8, symmetric=True, normed=True)
    for prop in ("contrast", "homogeneity", "energy", "correlation"):
        feats.extend(graycoprops(glcm, prop).ravel())
    return np.nan_to_num(np.asarray(feats, dtype=np.float32))


FEATURE_COUNT = len(extract(Image.new("RGB", (64, 64), (60, 140, 60))))
