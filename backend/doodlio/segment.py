"""Find the drawn character in a photo or canvas export and cut it out of its background.

Baseline/helper. The pipeline's mask comes from ``pipeline/meta_segment.py`` (Meta's algorithm);
this module still backs the limb-count baseline, ``darkness_map`` (blank-image check) and the
framing hints.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from skimage.filters import apply_hysteresis_threshold, threshold_otsu
from skimage.morphology import remove_small_objects

MIN_CONTRAST = 0.10  # weakest ink darkening we still accept as "a drawing"
_EIGHT = np.ones((3, 3), dtype=bool)


@dataclass
class Segmentation:
    mask: np.ndarray  # bool HxW: ink of the main character (outline holes NOT filled)
    bbox: tuple[int, int, int, int]  # x0, y0, x1, y1 (exclusive) of the main character
    other_characters: int  # additional sizeable figures found on the page
    contrast: float  # 0..1, how dark the ink is against the paper
    warnings: list[str] = field(default_factory=list)

    @property
    def found(self) -> bool:
        return self.mask.any()


def to_rgb(img: Image.Image) -> np.ndarray:
    """Flatten transparency onto white and return an HxWx3 uint8 array."""
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        canvas.alpha_composite(rgba)
        img = canvas
    return np.asarray(img.convert("RGB"))


def darkness_map(rgb: np.ndarray) -> np.ndarray:
    """Per-pixel 'how much darker/more saturated than the local paper', 0..1.

    Dividing by a heavily blurred local maximum removes shadows and uneven lighting from
    phone photos; taking the strongest channel keeps yellow or pastel crayon visible.
    """
    h, w = rgb.shape[:2]
    k = max(15, min(h, w) // 4) | 1
    f = rgb.astype(np.float32) + 1.0
    kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    paper = cv2.GaussianBlur(cv2.dilate(f, kern), (0, 0), k / 3)
    return (1.0 - np.clip(f / paper, 0.0, 1.0)).max(axis=2)


def segment(rgb: np.ndarray) -> Segmentation:
    h, w = rgb.shape[:2]
    d = darkness_map(rgb)
    contrast = float(np.percentile(d, 99.7))
    empty = np.zeros((h, w), dtype=bool)
    if contrast < MIN_CONTRAST:
        return Segmentation(empty, (0, 0, 0, 0), 0, contrast, ["low_contrast"])

    thr = float(np.clip(threshold_otsu(d), MIN_CONTRAST * 0.8, 0.5))
    mask = apply_hysteresis_threshold(d, thr * 0.6, thr)
    mask = remove_small_objects(mask, max_size=max(12, int(4e-5 * h * w)), connectivity=2)
    mask = cv2.morphologyEx(
        mask.astype(np.uint8), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    ).astype(bool)
    if not mask.any():
        return Segmentation(empty, (0, 0, 0, 0), 0, contrast, ["no_ink"])

    # Group ink that is close together: head, body and limbs of one character.
    r = max(3, int(0.03 * max(h, w)))
    dil = cv2.dilate(
        mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1,) * 2)
    )
    lab, n = ndi.label(dil, structure=_EIGHT)
    idx = np.arange(1, n + 1)
    areas = ndi.sum(mask, lab, idx)
    main = int(idx[int(np.argmax(areas))])
    boxes = ndi.find_objects(lab)

    def extent(i: int) -> int:
        sl = boxes[i - 1]
        return max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start)

    main_area, main_extent = float(areas[main - 1]), extent(main)
    others = sum(
        1
        for i in idx
        if i != main and areas[i - 1] >= 0.3 * main_area and extent(int(i)) >= 0.3 * main_extent
    )
    keep = mask & (lab == main)
    ys, xs = np.nonzero(keep)
    bbox = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    warnings = []
    if keep.sum() < 2e-4 * h * w or max(bbox[2] - bbox[0], bbox[3] - bbox[1]) < 0.08 * max(h, w):
        warnings.append("too_small")
    return Segmentation(keep, bbox, others, contrast, warnings)


def cutout_box(shape: tuple[int, int], bbox: tuple[int, int, int, int], pad: int = 6):
    h, w = shape[:2]
    x0, y0, x1, y1 = bbox
    return max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)


def cutout(rgb: np.ndarray, seg: Segmentation, pad: int = 6) -> np.ndarray:
    """RGBA crop of the character with the background made transparent."""
    x0, y0, x1, y1 = cutout_box(rgb.shape, seg.bbox, pad)
    m = seg.mask[y0:y1, x0:x1].astype(np.uint8)
    m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    filled = ndi.binary_fill_holes(m).astype(np.float32)
    alpha = np.clip(cv2.GaussianBlur(filled, (0, 0), 1.0) * 255, 0, 255).astype(np.uint8)
    return np.dstack([rgb[y0:y1, x0:x1], alpha])
