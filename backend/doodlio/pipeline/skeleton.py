"""Skeleton representation: COCO keypoints in, Meta's 16-joint character skeleton out.

Coordinates are in **frame space** (pixels of the framed image the pose model saw). Each joint
carries a confidence (when the model gives one) and a status, so a future limb-validation module
can annotate it and the child can confirm or correct it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from enum import StrEnum

import numpy as np

from .errors import SkeletonError

COCO_NAMES = (
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
)  # fmt: skip
N_COCO = len(COCO_NAMES)

# name -> (parent, COCO indices it is computed from). Order and names are Meta's, exactly as in
# examples/image_to_annotations.py; the renderer looks joints up by these names.
META_JOINTS: tuple[tuple[str, str | None, tuple[int, ...]], ...] = (
    ("root", None, (11, 12)),
    ("hip", "root", (11, 12)),
    ("torso", "hip", (5, 6)),
    ("neck", "torso", (0,)),
    ("right_shoulder", "torso", (6,)),
    ("right_elbow", "right_shoulder", (8,)),
    ("right_hand", "right_elbow", (10,)),
    ("left_shoulder", "torso", (5,)),
    ("left_elbow", "left_shoulder", (7,)),
    ("left_hand", "left_elbow", (9,)),
    ("right_hip", "root", (12,)),
    ("right_knee", "right_hip", (14,)),
    ("right_foot", "right_knee", (16,)),
    ("left_hip", "root", (11,)),
    ("left_knee", "left_hip", (13,)),
    ("left_foot", "left_knee", (15,)),
)
JOINT_NAMES = tuple(n for n, _, _ in META_JOINTS)


class JointStatus(StrEnum):
    OK = "ok"
    UNCERTAIN = "uncertain"
    ABSENT = "absent"
    USER_CONFIRMED = "user_confirmed"


@dataclass
class Joint:
    name: str
    parent: str | None
    x: float
    y: float
    confidence: float | None = None  # 0..1 when the pose model reports it, else None
    status: JointStatus = JointStatus.OK
    source: str = "model"  # model | derived | user
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "parent": self.parent,
            "x": self.x,
            "y": self.y,
            "confidence": self.confidence,
            "status": self.status.value,
            "source": self.source,
            "note": self.note,
        }


@dataclass
class Skeleton:
    width: int  # frame-space extent the coordinates live in
    height: int
    joints: list[Joint] = field(default_factory=list)

    def joint(self, name: str) -> Joint:
        for j in self.joints:
            if j.name == name:
                return j
        raise KeyError(name)

    @property
    def bones(self) -> list[tuple[str, str]]:
        """(parent, child) pairs, i.e. every joint except the root."""
        return [(j.parent, j.name) for j in self.joints if j.parent is not None]

    def copy(self) -> Skeleton:
        return Skeleton(self.width, self.height, [replace(j) for j in self.joints])

    def validate(self) -> None:
        names = [j.name for j in self.joints]
        if tuple(names) != JOINT_NAMES:
            raise SkeletonError("Skeleton joints do not match Meta's 16-joint layout.")
        for j in self.joints:
            if not (math.isfinite(j.x) and math.isfinite(j.y)):
                raise SkeletonError(f"Joint {j.name} has a non-finite position.")
            if j.parent is not None and j.parent not in names:
                raise SkeletonError(f"Joint {j.name} has unknown parent {j.parent}.")

    def move(self, name: str, x: float, y: float) -> None:
        """A child dragged a joint: set the position and mark it ``user_confirmed``."""
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise SkeletonError(f"Joint {name} must stay inside the frame.", code="joint_outside")
        j = self.joint(name)
        j.x, j.y, j.source, j.status = float(x), float(y), "user", JointStatus.USER_CONFIRMED

    def clamp_inside(self) -> list[str]:
        """Pull any joint the model placed outside the frame back onto it; returns notes."""
        notes = []
        for j in self.joints:
            cx = min(max(j.x, 0.0), self.width - 1.0)
            cy = min(max(j.y, 0.0), self.height - 1.0)
            if (cx, cy) != (j.x, j.y):
                notes.append(f"{j.name} was outside the frame and was moved to its edge")
                j.x, j.y = cx, cy
                if j.status is JointStatus.OK:
                    j.status = JointStatus.UNCERTAIN
                    j.note = "predicted outside the frame"
        return notes

    def to_dict(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "joints": [j.to_dict() for j in self.joints],
            "bones": [list(b) for b in self.bones],
        }

    @classmethod
    def from_dict(cls, d: dict) -> Skeleton:
        sk = cls(
            int(d["width"]),
            int(d["height"]),
            [
                Joint(
                    j["name"],
                    j["parent"],
                    float(j["x"]),
                    float(j["y"]),
                    j.get("confidence"),
                    JointStatus(j.get("status", "ok")),
                    j.get("source", "model"),
                    j.get("note", ""),
                )
                for j in d["joints"]
            ],
        )
        sk.validate()
        return sk

    def to_char_cfg(self, offset: tuple[int, int] = (0, 0), size: tuple[int, int] | None = None):
        """Meta's ``char_cfg.yaml`` dict. Joints become ints strictly inside ``size`` because
        Meta's loader asserts ``0 <= x < width`` and ``0 <= y < height``.

        ``offset`` is the top-left of the crop the texture was cut with; returns (cfg, notes).
        """
        w, h = size or (self.width, self.height)
        notes: list[str] = []
        out = []
        for j in self.joints:
            x, y = round(j.x) - offset[0], round(j.y) - offset[1]
            cx, cy = min(max(x, 0), w - 1), min(max(y, 0), h - 1)
            if (cx, cy) != (x, y):
                notes.append(f"clamped {j.name} ({x},{y}) -> ({cx},{cy})")
            out.append({"loc": [cx, cy], "name": j.name, "parent": j.parent})
        return {"skeleton": out, "height": int(h), "width": int(w)}, notes

    @classmethod
    def from_keypoints(
        cls, keypoints: np.ndarray, scores: np.ndarray | None, width: int, height: int
    ) -> Skeleton:
        """Build Meta's skeleton from 17 COCO keypoints (``keypoints`` is 17x2, in frame pixels)."""
        kp = np.asarray(keypoints, dtype=float)
        if kp.shape != (N_COCO, 2) or not np.isfinite(kp).all():
            raise SkeletonError("Pose model returned malformed keypoints.", code="bad_keypoints")
        sc = None if scores is None else np.asarray(scores, dtype=float)
        joints = []
        for name, parent, idx in META_JOINTS:
            x, y = kp[list(idx)].mean(axis=0)
            conf = None if sc is None else float(sc[list(idx)].min())
            derived = len(idx) > 1
            joints.append(
                Joint(
                    name, parent, float(x), float(y), conf, source="derived" if derived else "model"
                )
            )
        sk = cls(width, height, joints)
        sk.validate()
        return sk
