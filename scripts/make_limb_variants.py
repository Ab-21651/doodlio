"""Make missing-limb / extra-limb training variants from drawings that are known to be fine.

    PYTHONPATH=backend python scripts/make_limb_variants.py SRC_DIR OUT_DIR [--limit N]

For every good drawing: frame it (same 1000x1000 idea as the app), find the skeleton with the
running pose model, split the character's pixels into head / torso / 4 limbs by nearest bone, then

* **missing** variants: paint a limb (or head) away with the estimated paper colour plus matching
  paper noise, so the edit is not a clean white patch the classifier could learn instead of
  the limb;
* **extra** variants: copy a limb, rotate it around its shoulder/hip and darken it onto the figure.

Writes ``OUT_DIR/{ok,missing_limb,extra_limb}/<name>__<variant>.png`` and ``manifest.csv``.
These are TRAINING data only: variants of one drawing must never be split across train and test
(group by the ``source`` column), and the final test set must be real hand-made drawings.
Needs the TorchServe pose model running (see README); the image never leaves loopback.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import urllib.request
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from doodlio.pipeline.meta_segment import segment

FRAME = 1000
MODEL = "drawn_humanoid_pose_estimator"
# COCO-17 keypoint indices
NOSE, LSHO, RSHO, LELB, RELB, LWRI, RWRI, LHIP, RHIP, LKNE, RKNE, LANK, RANK = (
    0,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    12,
    13,
    14,
    15,
    16,
)
MIN_SCORE = 0.5  # every limb end must be this sure on the source, or the source is skipped
MIN_LIMB_SHARE = 0.01  # a limb smaller than this share of the figure is too small to edit

MISSING = {
    "no_larm": ["l_arm"],
    "no_rarm": ["r_arm"],
    "no_arms": ["l_arm", "r_arm"],
    "no_lleg": ["l_leg"],
    "no_rleg": ["r_leg"],
    "no_legs": ["l_leg", "r_leg"],
    "no_head": ["head"],
    "no_larm_rleg": ["l_arm", "r_leg"],
    "no_rarm_lleg": ["r_arm", "l_leg"],
}
EXTRA = {
    "extra_arm_l": ["l_arm"],
    "extra_arm_r": ["r_arm"],
    "extra_leg_l": ["l_leg"],
    "extra_leg_r": ["r_leg"],
    "extra_arm_leg": ["l_arm", "r_leg"],
}
ROOT = {"l_arm": LSHO, "r_arm": RSHO, "l_leg": LHIP, "r_leg": RHIP}


def to_frame(path: Path) -> np.ndarray:
    """Crop to the ink, pad to a square in the paper colour, resize to FRAME x FRAME."""
    img = Image.open(path)
    if img.mode in ("RGBA", "LA", "P"):  # transparent PNGs: paper is white, not black
        img = img.convert("RGBA")
        img = Image.alpha_composite(Image.new("RGBA", img.size, (255, 255, 255, 255)), img)
    img = img.convert("RGB")
    scale = 1200 / max(img.size)
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    rgb = np.asarray(img)
    # Meta's segmentation is local (adaptive threshold), so shadows and gradients on a photo
    # do not stretch the crop the way a global ink threshold would.
    ys, xs = np.nonzero(segment(rgb) > 0)
    if len(xs) < 50:
        raise ValueError("no drawing found")
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    pad = int(0.08 * max(x1 - x0, y1 - y0)) + 10
    crop = rgb[max(y0 - pad, 0) : y1 + pad + 1, max(x0 - pad, 0) : x1 + pad + 1]
    h, w = crop.shape[:2]
    s = max(h, w)
    canvas = np.empty((s, s, 3), np.uint8)
    canvas[:] = np.median(crop.reshape(-1, 3), axis=0).astype(np.uint8)
    canvas[(s - h) // 2 : (s - h) // 2 + h, (s - w) // 2 : (s - w) // 2 + w] = crop
    return cv2.resize(canvas, (FRAME, FRAME), interpolation=cv2.INTER_AREA)


def pose(frame: np.ndarray, url: str) -> np.ndarray:
    """17x3 array (x, y, score) from the TorchServe pose model."""
    buf = io.BytesIO()
    Image.fromarray(frame).save(buf, "PNG")
    req = urllib.request.Request(
        f"{url}/predictions/{MODEL}", data=buf.getvalue(), headers={"Content-Type": "image/png"}
    )
    out = json.load(urllib.request.urlopen(req, timeout=60))
    if not out:
        raise ValueError("no skeleton detected")
    return np.asarray(out[0]["keypoints"], dtype=float)


def seg_dist(px: np.ndarray, py: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Distance from every pixel to the segment a-b."""
    ab = b - a
    t = ((px - a[0]) * ab[0] + (py - a[1]) * ab[1]) / max(float(ab @ ab), 1e-6)
    t = np.clip(t, 0, 1)
    return np.hypot(px - (a[0] + t * ab[0]), py - (a[1] + t * ab[1]))


def regions(kp: np.ndarray, mask: np.ndarray) -> dict[str, np.ndarray]:
    """Assign each character pixel to head / torso / l_arm / r_arm / l_leg / r_leg (bool maps)."""
    p = kp[:, :2]
    neck, hips = (p[LSHO] + p[RSHO]) / 2, (p[LHIP] + p[RHIP]) / 2
    top = p[NOSE] + (p[NOSE] - neck) * 0.9
    groups = {
        "head": ([(neck, top)], 1.0),
        "torso": ([(neck, hips), (p[LSHO], p[RSHO]), (p[LHIP], p[RHIP])], 0.85),
        "l_arm": ([(p[LSHO], p[LELB]), (p[LELB], p[LWRI])], 1.0),
        "r_arm": ([(p[RSHO], p[RELB]), (p[RELB], p[RWRI])], 1.0),
        "l_leg": ([(p[LHIP], p[LKNE]), (p[LKNE], p[LANK])], 1.0),
        "r_leg": ([(p[RHIP], p[RKNE]), (p[RKNE], p[RANK])], 1.0),
    }
    py, px = np.mgrid[0:FRAME, 0:FRAME].astype(np.float32)
    names = list(groups)
    dist = np.stack(
        [
            np.minimum.reduce([seg_dist(px, py, a, b) for a, b in segs]) * w
            for segs, w in groups.values()
        ]
    )
    label = dist.argmin(axis=0)
    return {n: (label == i) & mask for i, n in enumerate(names)}


def paper(frame: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, float]:
    """Estimate the paper under the figure, and the noise level of the paper."""
    small = cv2.resize(frame, (250, 250), interpolation=cv2.INTER_AREA)
    m = cv2.dilate(
        cv2.resize(mask.astype(np.uint8), (250, 250), interpolation=cv2.INTER_NEAREST),
        np.ones((5, 5), np.uint8),
    )
    bg = cv2.resize(
        cv2.inpaint(small, m, 5, cv2.INPAINT_TELEA), (FRAME, FRAME), interpolation=cv2.INTER_CUBIC
    )
    resid = frame.astype(np.float32) - bg.astype(np.float32)
    free = ~cv2.dilate(mask.astype(np.uint8), np.ones((15, 15), np.uint8)).astype(bool)
    return bg, float(resid[free].std()) if free.any() else 2.0


def remove(frame, parts, reg, bg, sigma, rng):
    region = np.zeros((FRAME, FRAME), np.uint8)
    for part in parts:
        region |= reg[part].astype(np.uint8)
    region = cv2.dilate(region, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    alpha = cv2.GaussianBlur(region.astype(np.float32), (0, 0), 1.5)[..., None]
    fill = bg.astype(np.float32) + rng.normal(0, sigma, frame.shape).astype(np.float32)
    return np.clip(frame * (1 - alpha) + fill * alpha, 0, 255).astype(np.uint8)


def add_limbs(frame, parts, reg, kp, mask):
    """Copy each part, rotate it about its root joint, darken it on. None if nothing fits."""
    out = frame.copy()
    for part in parts:
        src = cv2.dilate(reg[part].astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        root = kp[ROOT[part], :2]
        best = None
        for ang in (35, -35, 50, -50, 65, -65, 80, -80, 25, -25):
            m = cv2.getRotationMatrix2D((float(root[0]), float(root[1])), ang, 1.0)
            rm = (
                cv2.warpAffine(src.astype(np.uint8), m, (FRAME, FRAME), flags=cv2.INTER_NEAREST) > 0
            )
            if not rm.any() or rm[0].any() or rm[-1].any() or rm[:, 0].any() or rm[:, -1].any():
                continue
            overlap = (rm & mask & ~src).sum() / rm.sum()
            if best is None or overlap < best[0]:
                best = (overlap, m, rm)
        if best is None or best[0] > 0.2:
            return None
        _, m, rm = best
        rot = cv2.warpAffine(
            frame, m, (FRAME, FRAME), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
        )
        out[rm] = np.minimum(out[rm], rot[rm])
    return out


def pick(variants: dict, n: int, rng) -> list[tuple[str, list[str]]]:
    """All variants, or a random subset of n (siblings of one drawing are near-duplicates)."""
    items = list(variants.items())
    if n and n < len(items):
        items = [items[i] for i in sorted(rng.choice(len(items), n, replace=False))]
    return items


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--limit", type=int, default=0, help="only the first N drawings")
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument(
        "--missing-per-source",
        type=int,
        default=0,
        help="random subset of the missing variants per drawing (0 = all)",
    )
    ap.add_argument(
        "--extra-per-source",
        type=int,
        default=0,
        help="random subset of the extra variants per drawing (0 = all)",
    )
    a = ap.parse_args()
    out = Path(a.out)
    for d in ("ok", "missing_limb", "extra_limb"):
        (out / d).mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(0)
    rows, skipped = [], []
    exts = (".png", ".jpg", ".jpeg")
    files = sorted(p for p in Path(a.src).iterdir() if p.suffix.lower() in exts)
    for path in files[: a.limit or None]:
        try:
            frame = to_frame(path)
            kp = pose(frame, a.url)
            low = [
                i
                for i in (LELB, RELB, LWRI, RWRI, LKNE, RKNE, LANK, RANK, NOSE)
                if kp[i, 2] < MIN_SCORE
            ]
            if low:
                raise ValueError(f"pose unsure about keypoints {low}")
            mask = segment(frame) > 0
            reg = regions(kp, mask)
            area = max(int(mask.sum()), 1)
            small = [
                n
                for n in ("head", "l_arm", "r_arm", "l_leg", "r_leg")
                if reg[n].sum() / area < MIN_LIMB_SHARE
            ]
            if small:
                raise ValueError(f"{small} too small to edit")
        except Exception as exc:  # noqa: BLE001 - report and carry on with the next drawing
            skipped.append((path.name, str(exc)))
            continue
        bg, sigma = paper(frame, mask)
        stem = path.stem.replace(" ", "_")
        jobs = [("orig", "ok", [], frame)]
        jobs += [
            (v, "missing_limb", p, remove(frame, p, reg, bg, sigma, rng))
            for v, p in pick(MISSING, a.missing_per_source, rng)
        ]
        for v, p in pick(EXTRA, a.extra_per_source, rng):
            img = add_limbs(frame, p, reg, kp, mask)
            if img is None:
                skipped.append((f"{path.name}:{v}", "no rotation fits without overlapping"))
            else:
                jobs.append((v, "extra_limb", p, img))
        for v, cls, parts, img in jobs:
            name = f"{stem}__{v}.png"
            Image.fromarray(img).save(out / cls / name)
            rows.append(
                {
                    "file": f"{cls}/{name}",
                    "source": stem,
                    "variant": v,
                    "class": cls,
                    "parts": "+".join(parts),
                }
            )
    with open(out / "manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["file", "source", "variant", "class", "parts"])
        w.writeheader()
        w.writerows(rows)
    with open(out / "skipped.txt", "w") as f:
        f.writelines(f"{n}\t{why}\n" for n, why in skipped)
    print(f"{len(rows)} images written, {len(skipped)} skipped (see skipped.txt)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
