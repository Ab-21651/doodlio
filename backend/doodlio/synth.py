"""Synthetic child-style drawings with a known number of arms and legs.

Used for the accuracy benchmark and for the unit tests. Figures are hand-wobbly, come in several
body styles and paper/ink colours, and can have missing or extra limbs.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import cv2
import numpy as np

STYLES = ("stick", "dress", "boxy", "round")


@dataclass
class Spec:
    style: str = "stick"
    arms: int = 2
    legs: int = 2
    hands: bool = False  # draw finger fans on hand ends
    seed: int = 0

    @property
    def label(self) -> str:
        if self.arms == 2 and self.legs == 2:
            return "ok"
        return "missing_limb" if self.arms + self.legs < 4 else "extra_limb"


def _wob(rng: random.Random, pts, amp: float, n: int = 6):
    """Densify a polyline and jitter it a little, like a shaky hand."""
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        for i in range(n):
            t = i / n
            out.append(
                (x0 + (x1 - x0) * t + rng.gauss(0, amp), y0 + (y1 - y0) * t + rng.gauss(0, amp))
            )
    out.append(pts[-1])
    return np.array(out, dtype=np.int32).reshape(-1, 1, 2)


def _angles(rng: random.Random, n: int, lo: float, hi: float):
    """n angles (deg) spread inside [lo, hi] with a minimum separation."""
    if n == 1:
        return [rng.uniform(lo, hi)]
    step = (hi - lo) / (n - 1)
    return [lo + step * i + rng.uniform(-0.12, 0.12) * step for i in range(n)]


def render(spec: Spec, size: int = 512) -> np.ndarray:
    rng = random.Random(spec.seed)
    S = size
    ink = tuple(
        int(c)
        for c in rng.choice(
            [(20, 20, 30), (40, 40, 160), (30, 110, 40), (170, 40, 40), (90, 40, 130)]
        )
    )
    paper = np.array(
        rng.choice([(255, 255, 255), (250, 246, 232), (240, 240, 245)]), dtype=np.float32
    )
    img = np.ones((S, S, 3), np.float32) * paper
    # lighting gradient + grain, as on a phone photo
    gx = np.linspace(rng.uniform(0.82, 1.0), rng.uniform(0.9, 1.0), S)[None, :, None]
    gy = np.linspace(rng.uniform(0.9, 1.0), rng.uniform(0.85, 1.0), S)[:, None, None]
    img = img * gx * gy + np.random.RandomState(spec.seed).normal(0, 2.0, img.shape)
    img = np.clip(img, 0, 255).astype(np.uint8)
    thick = rng.randint(3, 6)
    amp = rng.uniform(0.5, 1.6)

    H = rng.uniform(0.62, 0.8) * S  # figure height
    cx = S / 2 + rng.uniform(-0.06, 0.06) * S
    top = (S - H) / 2 + rng.uniform(-0.03, 0.03) * S
    head_r = H * rng.uniform(0.10, 0.13)
    hy = top + head_r
    neck = hy + head_r
    hip = neck + H * rng.uniform(0.30, 0.36)
    sh = neck + H * 0.05
    limb = H * rng.uniform(0.27, 0.33)

    def line(pts):
        cv2.polylines(img, [_wob(rng, pts, amp)], False, ink, thick, cv2.LINE_AA)

    # head with a face
    cv2.polylines(
        img,
        [
            _wob(
                rng,
                [
                    (cx + head_r * math.cos(a), hy + head_r * math.sin(a))
                    for a in np.linspace(0, 2 * math.pi + 0.15, 14)
                ],
                amp * 0.6,
                2,
            )
        ],
        False,
        ink,
        thick,
        cv2.LINE_AA,
    )
    for dx in (-0.35, 0.35):
        cv2.circle(
            img, (int(cx + dx * head_r), int(hy - 0.15 * head_r)), max(1, thick // 2), ink, -1
        )
    line([(cx - 0.4 * head_r, hy + 0.4 * head_r), (cx + 0.4 * head_r, hy + 0.4 * head_r)])
    if rng.random() < 0.4:  # hair spikes
        for k in range(rng.randint(2, 4)):
            a = math.radians(-60 - 20 * k + rng.uniform(-6, 6))
            line(
                [
                    (cx + head_r * math.cos(a), hy + head_r * math.sin(a)),
                    (cx + 1.35 * head_r * math.cos(a), hy + 1.35 * head_r * math.sin(a)),
                ]
            )

    # torso
    wid = H * rng.uniform(0.09, 0.14)
    if spec.style == "stick":
        line([(cx, neck), (cx, hip)])
        sw = 0
    elif spec.style == "dress":
        flare = H * rng.uniform(0.14, 0.2)
        hip = neck + H * rng.uniform(0.30, 0.38)
        pts = np.array(
            [(cx - wid * 0.6, neck), (cx + wid * 0.6, neck), (cx + flare, hip), (cx - flare, hip)],
            np.int32,
        )
        if rng.random() < 0.5:
            cv2.fillPoly(
                img, [pts], tuple(int(c) for c in np.clip(np.array(ink) * 0.5 + 120, 0, 255))
            )
        cv2.polylines(img, [pts.reshape(-1, 1, 2)], True, ink, thick, cv2.LINE_AA)
        sw = wid * 0.6
    elif spec.style == "boxy":
        pts = np.array(
            [(cx - wid, neck), (cx + wid, neck), (cx + wid, hip), (cx - wid, hip)], np.int32
        )
        if rng.random() < 0.5:
            cv2.fillPoly(
                img, [pts], tuple(int(c) for c in np.clip(np.array(ink) * 0.4 + 140, 0, 255))
            )
        cv2.polylines(img, [pts.reshape(-1, 1, 2)], True, ink, thick, cv2.LINE_AA)
        sw = wid
    else:  # round belly
        cv2.ellipse(
            img,
            (int(cx), int((neck + hip) / 2)),
            (int(wid * 1.3), int((hip - neck) / 2)),
            0,
            0,
            360,
            ink,
            thick,
            cv2.LINE_AA,
        )
        sw = wid * 1.2

    def limb_path(x0, y0, deg, length):
        a = math.radians(deg)
        mx, my = x0 + 0.5 * length * math.cos(a), y0 + 0.5 * length * math.sin(a)
        b = a + math.radians(rng.uniform(-18, 18))
        return [
            (x0, y0),
            (mx, my),
            (mx + 0.5 * length * math.cos(b), my + 0.5 * length * math.sin(b)),
            b,
        ]

    def hand(x, y, a):
        for da in (-30, 0, 30):
            t = a + math.radians(da)
            line([(x, y), (x + 0.2 * limb * math.cos(t), y + 0.2 * limb * math.sin(t))])

    # arms: per side, slot 0 hangs out-and-down, slot 1 is raised; a lone arm picks either
    arm_angles = []
    for i in range(spec.arms):
        side = -1 if i % 2 == 0 else 1
        slot = i // 2 if spec.arms > 1 else rng.randint(0, 1)
        below = (
            (rng.uniform(30, 55)) if slot == 0 else -rng.uniform(25, 50)
        )  # degrees below horizontal
        arm_angles.append((side, below))
    for side, below in arm_angles:
        deg = below if side > 0 else 180 - below
        x0, y0 = cx + side * sw, sh
        p = limb_path(x0, y0, deg, limb)
        line(p[:3])
        end = (p[2][0] + 0.5 * limb * math.cos(p[3]), p[2][1] + 0.5 * limb * math.sin(p[3]))
        line([p[2], end])
        if spec.hands:
            hand(end[0], end[1], p[3])

    # legs: fan below the hip, always clearly apart
    if spec.legs:
        spread = {1: [90], 2: [66, 114], 3: [56, 90, 124], 4: [50, 74, 106, 130]}[min(spec.legs, 4)]
        for deg in spread:
            deg += rng.uniform(-4, 4)
            x0, y0 = (
                cx + (math.cos(math.radians(deg)) * wid * 0.5 if spec.style != "stick" else 0),
                hip,
            )
            p = limb_path(x0, y0, deg, limb * 1.15)
            line(p[:3])
            end = (p[2][0] + 0.55 * limb * math.cos(p[3]), p[2][1] + 0.55 * limb * math.sin(p[3]))
            line([p[2], end])
            if rng.random() < 0.5:  # a foot
                line(
                    [end, (end[0] + 0.12 * limb * (1 if end[0] > cx else -1), end[1] + 0.02 * limb)]
                )
    return img


def dataset(n_per_class: int = 20, seed0: int = 1000):
    """Balanced specs: ok / missing arm / missing leg / extra arm / extra leg."""
    rng = random.Random(seed0)
    cases = [(2, 2), (1, 2), (2, 1), (3, 2), (2, 3), (1, 1), (4, 2), (2, 4)]
    specs = []
    for arms, legs in cases:
        reps = n_per_class * (2 if (arms, legs) == (2, 2) else 1) // 1
        for _ in range(reps):
            specs.append(
                Spec(rng.choice(STYLES), arms, legs, rng.random() < 0.3, rng.randrange(10**6))
            )
    return specs
