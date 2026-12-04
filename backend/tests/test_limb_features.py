"""Golden values for the limb features, measured on a drawn stick figure.

If these move, the exported model (trained on the old values) no longer matches the code: retrain
with ``scripts/limb_checker.py`` / ``scripts/export_limb_model.py`` or fix the regression.
"""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from doodlio.pipeline.limb_features import FRAME, PARTS, part_features

POINTS = {
    0: (500, 200),
    5: (440, 330),
    6: (560, 330),
    7: (380, 420),
    8: (620, 420),
    9: (330, 520),
    10: (670, 520),
    11: (465, 560),
    12: (535, 560),
    13: (450, 700),
    14: (550, 700),
    15: (440, 860),
    16: (560, 860),
}
BONES = [
    (5, 6),
    (5, 7),
    (7, 9),
    (6, 8),
    (8, 10),
    (5, 11),
    (6, 12),
    (11, 12),
    (11, 13),
    (13, 15),
    (12, 14),
    (14, 16),
]
INK, PAPER = (20, 20, 20), (235, 235, 235)


def figure() -> tuple[np.ndarray, np.ndarray]:
    img = np.full((FRAME, FRAME, 3), PAPER[0], np.uint8)
    kp = np.zeros((17, 3))
    kp[:, 2] = 0.9
    for i, (x, y) in POINTS.items():
        kp[i, :2] = (x, y)
    cv2.circle(img, (500, 230), 60, INK, 6)
    cv2.line(img, (500, 290), (500, 330), INK, 8)
    for a, b in BONES:
        cv2.line(img, POINTS[a], POINTS[b], INK, 8)
    return img, kp


def test_one_row_per_part_with_the_same_features():
    img, kp = figure()
    parts = part_features(img, kp)
    assert tuple(parts) == tuple(PARTS) or set(parts) == set(PARTS)
    assert len({tuple(sorted(p)) for p in parts.values()}) == 1 and len(parts["head"]) == 21


def test_a_complete_figure():
    img, kp = figure()
    arm = part_features(img, kp)["l_arm"]
    assert arm["score_min"] == pytest.approx(0.9)
    assert arm["end_ink_dist"] == pytest.approx(0.0, abs=1e-3)  # ink right at the wrist
    assert arm["cov_ink"] == pytest.approx(1.0)  # the whole bone lies on ink
    assert arm["region"] == pytest.approx(0.0733, abs=2e-3)
    assert arm["band_ink"] == pytest.approx(12.395, abs=0.1)
    assert arm["unexp_root"] == pytest.approx(0.1701, abs=2e-3)


def test_an_erased_arm_the_pose_model_still_believes_in():
    img, kp = figure()
    cv2.line(img, POINTS[6], POINTS[8], PAPER, 14)  # erase the right upper arm; keypoints unchanged
    arm = part_features(img, kp)["r_arm"]
    assert arm["score_min"] == pytest.approx(0.9)  # the pose model is still confident...
    assert arm["cov_ink"] == pytest.approx(0.5, abs=0.01)  # ...but half the bone has no ink
    assert arm["band_ink"] == pytest.approx(7.494, abs=0.1)


def test_an_extra_limb_leaves_ink_the_skeleton_does_not_explain():
    img, kp = figure()
    base = part_features(img, kp)["l_arm"]["unexp_root"]
    cv2.line(img, (440, 330), (330, 300), INK, 8)  # a third arm off the left shoulder
    extra = part_features(img, kp)["l_arm"]
    assert extra["unexp_root"] == pytest.approx(0.1951, abs=2e-3)
    assert extra["unexp_root"] > base
