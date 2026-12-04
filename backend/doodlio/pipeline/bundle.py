"""Write the character bundle Meta's renderer reads.

Files: ``texture.png``, ``mask.png``, ``char_cfg.yaml``.

The bundle is cut from the framed image. Meta crops to the detector's bounding box; we have no
detector, so we crop to the union of the character mask and the joints (plus a margin) instead,
which keeps the character a sensible size in the rendered video. Joint coordinates are shifted by
the crop offset, rounded and clamped inside the image because Meta's loader asserts that.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import yaml
from PIL import Image

from .errors import SegmentationError
from .skeleton import JointStatus, Skeleton
from .store import write_json

MARGIN = 0.05  # crop margin as a share of the longest side
MIN_MASK_FRACTION = 0.001  # mask must cover at least this share of the frame

_COLORS = {  # BGR for OpenCV
    JointStatus.OK: (154, 79, 255),
    JointStatus.UNCERTAIN: (0, 200, 255),
    JointStatus.ABSENT: (60, 60, 230),
    JointStatus.USER_CONFIRMED: (176, 194, 18),
}


@dataclass
class BundleInfo:
    directory: Path
    crop: tuple[int, int, int, int]  # x0, y0, x1, y1 in frame space
    size: tuple[int, int]  # texture width, height
    notes: list[str] = field(default_factory=list)


def draw_overlay(rgb: np.ndarray, sk: Skeleton, scale: float = 1.0) -> np.ndarray:
    """Return a copy of ``rgb`` with bones and status-coloured joints drawn on it."""
    img = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR).copy()
    pt = {j.name: (round(j.x * scale), round(j.y * scale)) for j in sk.joints}
    for parent, child in sk.bones:
        cv2.line(img, pt[parent], pt[child], (60, 40, 36), 3, cv2.LINE_AA)
    for j in sk.joints:
        cv2.circle(img, pt[j.name], 8, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(img, pt[j.name], 6, _COLORS[j.status], -1, cv2.LINE_AA)
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def crop_box(mask: np.ndarray, sk: Skeleton) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(mask)
    h, w = mask.shape
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    jx = [j.x for j in sk.joints]
    jy = [j.y for j in sk.joints]
    x0, x1 = min(x0, min(jx)), max(x1, max(jx) + 1)
    y0, y1 = min(y0, min(jy)), max(y1, max(jy) + 1)
    m = max(8, round(MARGIN * max(x1 - x0, y1 - y0)))
    return (
        int(max(0, x0 - m)),
        int(max(0, y0 - m)),
        int(min(w, x1 + m)),
        int(min(h, y1 + m)),
    )


def write_bundle(
    out_dir: Path, framed_rgb: np.ndarray, mask: np.ndarray, sk: Skeleton
) -> BundleInfo:
    if mask.shape != framed_rgb.shape[:2]:
        raise SegmentationError("Mask and image sizes differ.", code="mask_size_mismatch")
    if (mask > 0).mean() < MIN_MASK_FRACTION:
        raise SegmentationError(
            "The character mask is almost empty, so there is nothing to animate.",
            code="mask_empty",
        )
    sk.validate()
    out_dir.mkdir(parents=True, exist_ok=True)
    x0, y0, x1, y1 = crop_box(mask, sk)
    tex = framed_rgb[y0:y1, x0:x1]
    msk = mask[y0:y1, x0:x1]
    h, w = msk.shape
    cfg, notes = sk.to_char_cfg(offset=(x0, y0), size=(w, h))

    Image.fromarray(tex).convert("RGBA").save(out_dir / "texture.png")
    Image.fromarray(msk, "L").save(out_dir / "mask.png")
    with open(out_dir / "char_cfg.yaml", "w") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)
    shifted = sk.copy()
    for j in shifted.joints:
        j.x, j.y = j.x - x0, j.y - y0
    shifted.width, shifted.height = w, h
    Image.fromarray(draw_overlay(tex, shifted)).save(out_dir / "joint_overlay.png")
    info = BundleInfo(out_dir, (x0, y0, x1, y1), (w, h), notes)
    write_json(
        out_dir / "bundle.json",
        {"crop": [x0, y0, x1, y1], "size": [w, h], "notes": notes, "source": "doodlio"},
    )
    return info
