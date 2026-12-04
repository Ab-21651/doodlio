"""Evidence figures: framed drawing, Meta's character mask and the detected skeleton, side by side.

    PYTHONPATH=backend:scripts python scripts/evidence_figures.py OUT.jpg URL NAME=PATH ...

URL is the TorchServe base (e.g. http://127.0.0.1:8080). Each drawing is cropped to its figure the
way a child frames it, cut out with the classical segmentation ported from Meta's AnimatedDrawings
and run through Meta's pose model. The 16-joint skeleton is built with the app's own
``Skeleton.from_keypoints``. Joint dots are green at confidence 0.5 or more, amber below 0.5 and
red below 0.25. One JPEG is written per call.
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import make_limb_variants as mv
import numpy as np

from doodlio.pipeline import meta_segment
from doodlio.pipeline.skeleton import Skeleton

PANEL = 320


def small(img: np.ndarray) -> np.ndarray:
    return cv2.resize(img, (PANEL, PANEL), interpolation=cv2.INTER_AREA)


def mask_panel(frame: np.ndarray, mask: np.ndarray) -> np.ndarray:
    tint = frame.copy()
    tint[mask > 0] = (0.45 * tint[mask > 0] + 0.55 * np.array([111, 182, 238])).astype(np.uint8)
    cnts, _ = cv2.findContours(
        (mask > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE
    )
    cv2.drawContours(tint, cnts, -1, (43, 33, 28), 4)
    return tint


def skeleton_panel(frame: np.ndarray, sk: Skeleton) -> np.ndarray:
    img = frame.copy()
    pt = {j.name: (round(j.x), round(j.y)) for j in sk.joints}
    for parent, child in sk.bones:
        cv2.line(img, pt[parent], pt[child], (43, 33, 28), 5, cv2.LINE_AA)
    for j in sk.joints:
        c = j.confidence if j.confidence is not None else 1.0
        col = (55, 185, 133) if c >= 0.5 else (245, 162, 58) if c >= 0.25 else (229, 72, 77)
        cv2.circle(img, pt[j.name], 13, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(img, pt[j.name], 10, col, -1, cv2.LINE_AA)
    return img


def caption(panel: np.ndarray, text: str) -> np.ndarray:
    bar = np.full((34, panel.shape[1], 3), 251, np.uint8)
    cv2.putText(bar, text, (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (43, 33, 28), 1, cv2.LINE_AA)
    return np.vstack([panel, bar])


def row(name: str, path: Path, url: str) -> np.ndarray:
    frame = mv.to_frame(path)
    mask = meta_segment.segment(frame)
    kp = mv.pose(frame, url)
    sk = Skeleton.from_keypoints(kp[:, :2], kp[:, 2], frame.shape[1], frame.shape[0])
    limbs = [j.confidence for j in sk.joints if j.name.endswith(("hand", "foot", "elbow", "knee"))]
    low = min(limbs) if limbs else 0.0
    panels = [
        caption(small(frame), f"{name}: framed drawing"),
        caption(small(mask_panel(frame, mask)), f"mask {100 * (mask > 0).mean():.0f}% of frame"),
        caption(small(skeleton_panel(frame, sk)), f"skeleton, lowest limb score {low:.2f}"),
    ]
    return np.hstack(panels)


def main() -> None:
    out, url = Path(sys.argv[1]), sys.argv[2]
    rows = []
    for spec in sys.argv[3:]:
        name, path = spec.split("=", 1)
        try:
            rows.append(row(name, Path(path), url))
        except Exception as exc:  # noqa: BLE001 - report the failure in the figure and carry on
            blank = np.full((PANEL + 34, 3 * PANEL, 3), 251, np.uint8)
            cv2.putText(
                blank, f"{name}: {exc}"[:90], (8, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 200), 1
            )
            rows.append(blank)
    cols = 2 if len(rows) > 2 else 1
    if len(rows) % cols:
        rows.append(np.full_like(rows[0], 251))
    grid = np.vstack([np.hstack(rows[i : i + cols]) for i in range(0, len(rows), cols)])
    cv2.imwrite(str(out), cv2.cvtColor(grid, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88])
    print("wrote", out, grid.shape)


if __name__ == "__main__":
    main()
