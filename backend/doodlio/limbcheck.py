"""EVALUATION BASELINE: count the arms and legs of a hand-drawn character.

This no longer gates the product flow (the Meta AnimatedDrawings pipeline in ``pipeline/``
replaces it). It is kept so a future ``LimbValidator`` (``pipeline/validation.py``) can be
benchmarked against it with ``tests/test_limbcheck.py``. Still reachable as ``/api/analyze``.

This is a classical-vision heuristic, not a trained model:

1. Cut the character out (``segment``), fill its outline and normalise it to 256 px.
2. Skeletonise it. Thin strokes (limbs) stay as branches; the head and a dress/torso are *thick*
   regions, found by a morphological opening, and form the "core".
3. Every skeleton branch that ends outside the core and sticks out far enough is a limb tip.
   Finger fans (several short tips off one junction) count as one limb.
4. A person has 4 limbs. Fewer -> ``missing_limb``, more -> ``extra_limb``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from skimage.morphology import skeletonize

from .segment import segment, to_rgb

EXPECTED_LIMBS = 4
NORM = 256
CORE_R = 0.045  # core radius, fraction of the figure's longest side
MIN_LIMB = 0.09  # a branch must stick out of the core by this fraction to be a limb
MERGE = 0.12  # tips closer than this to their shared junction are fingers, merged into one limb
JOINT_TOL = 0.06  # tips whose junctions lie this close (fraction of L) belong to the same hand/foot

_N8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


@dataclass
class Report:
    # ok | missing_limb | extra_limb | no_character | multiple_characters | too_small | low_contrast
    verdict: str
    limbs: int = 0
    arms: int = 0
    legs: int = 0
    confidence: float = 0.0
    message: str = ""
    tips: list[tuple[float, float]] = field(
        default_factory=list
    )  # fractions 0..1 of the character's bounding box
    skeleton: list[list[tuple[float, float]]] = field(default_factory=list)
    bbox: tuple[int, int, int, int] = (0, 0, 0, 0)

    @property
    def accepted(self) -> bool:
        return self.verdict == "ok"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["accepted"] = self.accepted
        return d


def _neighbours(sk: np.ndarray) -> np.ndarray:
    return ndi.convolve(
        sk.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant"
    ) - sk.astype(np.uint8)


def _normalise(mask: np.ndarray) -> tuple[np.ndarray, float, tuple[int, int]]:
    ys, xs = np.nonzero(mask)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    crop = mask[y0:y1, x0:x1]
    # close pen gaps between head and body, then fill outlines
    k = max(3, int(0.012 * max(crop.shape)) | 1)
    crop = cv2.morphologyEx(
        crop.astype(np.uint8), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    )
    crop = ndi.binary_fill_holes(crop).astype(np.uint8)
    scale = (NORM - 8) / max(crop.shape)
    out = cv2.resize(
        crop,
        (max(1, round(crop.shape[1] * scale)), max(1, round(crop.shape[0] * scale))),
        interpolation=cv2.INTER_AREA,
    )
    canvas = np.zeros((NORM, NORM), np.uint8)
    oy, ox = (NORM - out.shape[0]) // 2, (NORM - out.shape[1]) // 2
    canvas[oy : oy + out.shape[0], ox : ox + out.shape[1]] = out > 0
    return canvas.astype(bool), scale, (ox, oy)


def _prune(sk: np.ndarray, min_len: int) -> np.ndarray:
    """Remove skeleton twigs shorter than ``min_len`` (stroke noise)."""
    sk = sk.copy()
    for _ in range(3):
        nb = _neighbours(sk) * sk
        ends = np.argwhere(sk & (nb == 1))
        changed = False
        for y, x in ends:
            path = _walk(sk, nb, (y, x))
            if path.length < min_len and path.stop == "junction":
                for p in path.pixels:
                    sk[p] = False
                changed = True
        if not changed:
            break
    return skeletonize(sk)


@dataclass
class _Path:
    pixels: list
    length: float
    stop: str  # junction | end | zone
    end: tuple[int, int]


def _walk(sk, nb, start, zone=None) -> _Path:
    """Follow a branch from an endpoint until a junction, another endpoint or the core zone."""
    h, w = sk.shape
    seen = {start}
    pix = [start]
    cur = start
    length = 0.0
    while True:
        nxt = None
        for dy, dx in _N8:
            y, x = cur[0] + dy, cur[1] + dx
            if not (0 <= y < h and 0 <= x < w) or not sk[y, x] or (y, x) in seen:
                continue
            if nxt is None or dy == 0 or dx == 0:  # prefer 4-neighbours so lengths stay stable
                nxt = (y, x)
        if nxt is None:
            return _Path(pix, length, "end", cur)
        length += float(np.hypot(nxt[0] - cur[0], nxt[1] - cur[1]))
        seen.add(nxt)
        if nb[nxt] >= 3:
            return _Path(pix, length, "junction", nxt)
        if zone is not None and zone[nxt]:
            return _Path(pix, length, "zone", nxt)
        pix.append(nxt)
        cur = nxt


def count_limbs(mask: np.ndarray) -> tuple[list[tuple[int, int]], np.ndarray, np.ndarray]:
    """Return limb tip pixels (y, x), the skeleton and the core zone for a normalised mask."""
    L = float(max(np.ptp(np.nonzero(mask)[0]), np.ptp(np.nonzero(mask)[1])) + 1)
    rho = max(2, int(round(CORE_R * L)))
    se = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rho + 1,) * 2)
    core = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, se).astype(bool)
    if (
        not core.any()
    ):  # pure stick figure with a tiny head: use the biggest blob of the distance transform
        dist = ndi.distance_transform_edt(mask)
        core = dist >= max(1.5, 0.7 * dist.max())
    zone = cv2.dilate(
        core.astype(np.uint8),
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * (rho + 2) + 1,) * 2),
    ).astype(bool)

    sk = skeletonize(mask)
    sk = _prune(sk, max(3, int(0.03 * L)))
    nb = _neighbours(sk) * sk
    ends = [tuple(p) for p in np.argwhere(sk & (nb == 1))]

    branches = []  # (tip, junction, length)
    for e in ends:
        if zone[e]:
            continue
        path = _walk(sk, nb, e, zone)
        if path.stop == "zone":
            length = path.length
            joint = path.end
        elif path.stop == "junction":
            length, joint = path.length, path.end
        else:  # isolated stroke not touching anything
            length, joint = path.length, e
        branches.append((e, joint, length))

    # Protrusion measured from the core, not from the nearest junction: use distance to the zone.
    dist_zone = ndi.distance_transform_edt(~zone)
    cand = [(t, j, ln) for t, j, ln in branches if dist_zone[t] >= MIN_LIMB * L]

    # Merge finger fans: tips sharing a junction (or within MERGE*L of each other's junction).
    limbs: list[tuple[int, int]] = []
    used = [False] * len(cand)
    for i, (_t, j, ln) in enumerate(cand):
        if used[i]:
            continue
        group = [i]
        for k in range(i + 1, len(cand)):
            t2, j2, ln2 = cand[k]
            if (
                not used[k]
                and np.hypot(j[0] - j2[0], j[1] - j2[1]) <= JOINT_TOL * L
                and max(ln, ln2) < MERGE * L
            ):
                group.append(k)
        for g in group:
            used[g] = True
        far = max(group, key=lambda g: dist_zone[cand[g][0]])
        limbs.append(cand[far][0])
    return limbs, sk, zone


def analyze(img: Image.Image) -> Report:
    rgb = to_rgb(img)
    seg = segment(rgb)
    if "low_contrast" in seg.warnings or not seg.found:
        return Report(
            "low_contrast" if "low_contrast" in seg.warnings else "no_character",
            message="We could not see a drawing. Try darker lines on plain paper.",
        )
    if "too_small" in seg.warnings:
        return Report(
            "too_small",
            bbox=seg.bbox,
            message="The drawing is too small. Fill more of the picture.",
        )
    if seg.other_characters:
        return Report(
            "multiple_characters",
            bbox=seg.bbox,
            message="We found more than one drawing. Please use one character at a time.",
        )

    mask, scale, (ox, oy) = _normalise(seg.mask)
    tips, sk, _zone = count_limbs(mask)
    ys, xs = np.nonzero(mask)
    cy = (ys.min() + ys.max()) / 2
    n = len(tips)
    arms = sum(1 for y, _ in tips if y < cy + 0.15 * NORM)
    legs = n - arms
    verdict = (
        "ok" if n == EXPECTED_LIMBS else ("missing_limb" if n < EXPECTED_LIMBS else "extra_limb")
    )
    msg = {
        "ok": "Looks like a character with two arms and two legs.",
        "missing_limb": "This character seems to be missing an arm or a leg.",
        "extra_limb": "This character seems to have an extra arm or leg.",
    }[verdict]
    bw, bh = seg.bbox[2] - seg.bbox[0], seg.bbox[3] - seg.bbox[1]

    def frac(y, x):  # position inside the character's bounding box, 0..1
        return (float(x) - ox) / scale / bw, (float(y) - oy) / scale / bh

    pts = [frac(y, x) for y, x in tips]
    sk_pts = [
        [
            (float(x) / NORM, float(y) / NORM)
            for y, x in np.argwhere(sk)[:: max(1, int(sk.sum() // 400))]
        ]
    ]
    return Report(verdict, n, arms, legs, 0.0, msg, pts, sk_pts, seg.bbox)
