"""Pose-aware features for the limb check: one row per body part.

Why these features: the pose model keeps a confident bone where a limb was erased (measured: on
about half of the hand-erased limbs it stayed at 0.6-0.9), so the signals are "is there ink at
the end of this limb / along its bone" and "is there ink the skeleton does not explain".
Everything is normalised by the figure's size. The functions assume a 1000 x 1000 frame (the
app's default); :mod:`pose_ink_validator` rescales other sizes first.

This is the production copy of the feature code in ``scripts/limb_checker.py``; a golden-value
test (``tests/test_limb_features.py``) keeps the two in step.
"""

from __future__ import annotations

import cv2
import numpy as np

from .meta_segment import segment

FRAME = 1000
NOSE, LSHO, RSHO = 0, 5, 6
LHIP, RHIP = 11, 12
ARMS = {"l_arm": (5, 7, 9), "r_arm": (6, 8, 10)}
LEGS = {"l_leg": (11, 13, 15), "r_leg": (12, 14, 16)}
PARTS = ("head", "l_arm", "r_arm", "l_leg", "r_leg")


def seg_dist(px: np.ndarray, py: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Distance from every pixel to the segment a-b."""
    ab = b - a
    t = ((px - a[0]) * ab[0] + (py - a[1]) * ab[1]) / max(float(ab @ ab), 1e-6)
    t = np.clip(t, 0, 1)
    return np.hypot(px - (a[0] + t * ab[0]), py - (a[1] + t * ab[1]))


def regions(kp: np.ndarray, mask: np.ndarray) -> dict[str, np.ndarray]:
    """Assign each character pixel to head, torso or a limb (the nearest bone wins)."""
    p = kp[:, :2]
    neck, hips = (p[LSHO] + p[RSHO]) / 2, (p[LHIP] + p[RHIP]) / 2
    top = p[NOSE] + (p[NOSE] - neck) * 0.9
    groups = {
        "head": ([(neck, top)], 1.0),
        "torso": ([(neck, hips), (p[LSHO], p[RSHO]), (p[LHIP], p[RHIP])], 0.85),
        "l_arm": ([(p[5], p[7]), (p[7], p[9])], 1.0),
        "r_arm": ([(p[6], p[8]), (p[8], p[10])], 1.0),
        "l_leg": ([(p[11], p[13]), (p[13], p[15])], 1.0),
        "r_leg": ([(p[12], p[14]), (p[14], p[16])], 1.0),
    }
    py, px = np.mgrid[0:FRAME, 0:FRAME].astype(np.float32)
    dist = np.stack(
        [
            np.minimum.reduce([seg_dist(px, py, a, b) for a, b in segs]) * w
            for segs, w in groups.values()
        ]
    )
    label = dist.argmin(axis=0)
    return {n: (label == i) & mask for i, n in enumerate(groups)}


def ink_map(frame: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY).astype(np.int16)
    return g < cv2.blur(g.astype(np.uint8), (51, 51)).astype(np.int16) - 14


def polyline_cover(pts: list[np.ndarray], cover: np.ndarray, n: int = 40) -> float:
    samples: list[np.ndarray] = []
    for a, b in zip(pts[:-1], pts[1:], strict=True):
        ts = np.linspace(0, 1, n // (len(pts) - 1), endpoint=False)
        samples += [a + (b - a) * t for t in ts]
    xy = np.clip(np.round(np.array(samples)).astype(int), 0, FRAME - 1)
    return float(cover[xy[:, 1], xy[:, 0]].mean())


def part_features(
    frame: np.ndarray, kp: np.ndarray, mask: np.ndarray | None = None
) -> dict[str, dict[str, float]]:
    """Feature rows for head, l_arm, r_arm, l_leg, r_leg.

    ``frame``: HxWx3 uint8, 1000x1000. ``kp``: 17x3 COCO keypoints (x, y, score) in frame pixels.
    ``mask``: bool character mask; computed with Meta's segmentation when omitted.
    """
    if mask is None:
        mask = segment(frame) > 0
    ink = ink_map(frame)
    ink_d = cv2.dilate(ink.astype(np.uint8), np.ones((11, 11), np.uint8)).astype(bool)
    mask_d = cv2.dilate(mask.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
    reg = regions(kp, mask)
    area = max(int(mask.sum()), 1)
    ys, xs = np.nonzero(mask)
    size = float(max(np.ptp(ys), np.ptp(xs), 1)) if len(xs) else 1.0
    p = kp[:, :2]
    to_ink = cv2.distanceTransform((~ink).astype(np.uint8), cv2.DIST_L2, 3)

    def at(pt: np.ndarray) -> tuple[int, int]:
        return int(np.clip(pt[1], 0, FRAME - 1)), int(np.clip(pt[0], 0, FRAME - 1))

    nose = p[NOSE]
    cnts, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hull = cv2.contourArea(cv2.convexHull(max(cnts, key=cv2.contourArea))) if cnts else 1.0
    neck, hips = (p[5] + p[6]) / 2, (p[11] + p[12]) / 2
    py, px = np.mgrid[0:FRAME, 0:FRAME].astype(np.float32)
    named = {
        "torso": (neck, hips),
        "shoulders": (p[5], p[6]),
        "hips": (p[11], p[12]),
        "neck": (neck, p[NOSE]),
    }
    for lname, (a, b, c) in {**ARMS, **LEGS}.items():
        named[lname + "_u"], named[lname + "_l"] = (p[a], p[b]), (p[b], p[c])
    dm = {k: seg_dist(px, py, *v) for k, v in named.items()}
    nd = np.minimum.reduce(list(dm.values()))
    n_ink = max(int(ink.sum()), 1)
    n_cc, _, stats, _ = cv2.connectedComponentsWithStats(ink_d.astype(np.uint8))
    n_components = float(min(int((stats[1:, cv2.CC_STAT_AREA] > 150).sum()), 10))
    ctx = {
        "kp_mean": float(kp[:, 2].mean()),
        "mask_share": area / (FRAME**2),
        "solidity": area / max(hull, 1.0),
        "ink_per_size": n_ink / size**2,
        "n_components": n_components,
    }

    def disc(pt: np.ndarray, r: float) -> np.ndarray:
        return np.hypot(px - pt[0], py - pt[1]) <= r * size

    parts: dict[str, dict[str, float]] = {}
    for lname, (a, b, c) in {**ARMS, **LEGS}.items():
        length = float(np.linalg.norm(p[a] - p[b]) + np.linalg.norm(p[b] - p[c]))
        near_root = disc(p[a], 0.3) & (nd > 0.06 * size)
        parts[lname] = {
            "kind": 0.0 if lname in ARMS else 1.0,
            "score_min": float(min(kp[b, 2], kp[c, 2])),
            "score_end": float(kp[c, 2]),
            "end_ink_dist": float(to_ink[at(p[c])]) / size,
            "mid_ink_dist": float(to_ink[at(p[b])]) / size,
            "end_in_mask": float(mask_d[at(p[c])]),
            "len": length / size,
            "cov_ink": polyline_cover([p[a], p[b], p[c]], ink_d),
            "cov_mask": polyline_cover([p[a], p[b], p[c]], mask_d),
            "region": reg[lname].sum() / area,
            "inkdens": ink[reg[lname]].sum() / (length + 1.0),
            "region_ink_share": ink[reg[lname]].sum() / n_ink,
            "band_ink": ink[np.minimum(dm[lname + "_u"], dm[lname + "_l"]) <= 0.05 * size].sum()
            / (length + 1.0),
            "end_disc_ink": float(ink[disc(p[c], 0.06)].mean()),
            "unexp_root": ink[near_root].sum() / n_ink,
            "unexp_root_abs": ink[near_root].sum() / size,
        }
    parts["head"] = {
        "kind": 2.0,
        "score_min": float(kp[NOSE, 2]),
        "score_end": float(kp[NOSE, 2]),
        "end_ink_dist": float(to_ink[at(nose)]) / size,
        "mid_ink_dist": 0.0,
        "end_in_mask": float(mask_d[at(nose)]),
        "len": 0.0,
        "cov_ink": 0.0,
        "cov_mask": 0.0,
        "region": reg["head"].sum() / area,
        "inkdens": float(ink[reg["head"]].sum() / (size + 1.0)),
        "region_ink_share": ink[reg["head"]].sum() / n_ink,
        "band_ink": 0.0,
        "end_disc_ink": float(ink[disc(nose, 0.06)].mean()),
        "unexp_root": 0.0,
        "unexp_root_abs": 0.0,
    }
    return {k: {**v, **ctx} for k, v in parts.items()}
