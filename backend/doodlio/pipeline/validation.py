"""Integration point for the future limb-validation module.

Pipeline position: **after skeleton generation, before mesh binding**::

    pose -> Skeleton -> LimbValidator.validate(ctx) -> apply_report -> user review -> bundle

Nothing here decides whether limbs are right. The default :class:`PassthroughValidator` marks the
skeleton unvalidated and changes nothing. A real validator implements :class:`LimbValidator` and
receives everything it needs in :class:`ValidationContext`: the framed image, the character mask,
the skeleton (coordinates, per-joint confidence, current status) and the frame geometry.

Status vocabulary (``skeleton.JointStatus``): ``ok``, ``uncertain``, ``absent``,
``user_confirmed``. Rules the pipeline enforces today:

* a validator may set ``ok`` / ``uncertain`` / ``absent`` but never overrides ``user_confirmed``;
* a joint left ``absent`` blocks binding until the child confirms it (``confirm``) or moves it,
  because Meta's rig needs all 16 joints.

Not implemented on purpose (future work): bone-coverage checks against the mask, collapsed-bone and
suspicious-joint detection, unexplained drawing regions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from .skeleton import JointStatus, Skeleton


@dataclass
class ValidationContext:
    image_rgb: np.ndarray  # HxWx3 uint8, the framed image the pose model saw
    mask: np.ndarray  # HxW uint8 0/255, character mask in the same frame space
    skeleton: Skeleton  # frame-space coordinates, confidence, status per joint
    frame_size: int
    transform: dict = field(default_factory=dict)  # original -> frame transform record
    # the pose model's raw 17 COCO keypoints as (x, y, score) in frame pixels, when it gave scores
    keypoints: np.ndarray | None = None


@dataclass
class JointAssessment:
    status: JointStatus
    note: str = ""


@dataclass
class BoneAssessment:
    parent: str
    child: str
    status: JointStatus
    coverage: float | None = None  # share of the bone lying on the mask (future validator)
    note: str = ""


@dataclass
class Region:
    """Part of the drawing no bone explains, e.g. a limb the skeleton has no joint for."""

    bbox: tuple[int, int, int, int]
    note: str = ""


@dataclass
class ValidationReport:
    validator: str
    validated: bool  # False = nothing was actually checked
    joints: dict[str, JointAssessment] = field(default_factory=dict)
    bones: list[BoneAssessment] = field(default_factory=list)
    unexplained: list[Region] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    needs_review: bool = False  # the child should take another look (no reason is given)
    details: dict = field(default_factory=dict)  # scores / thresholds, for debugging and the report

    def to_dict(self) -> dict:
        return {
            "validator": self.validator,
            "validated": self.validated,
            "joints": {
                k: {"status": v.status.value, "note": v.note} for k, v in self.joints.items()
            },
            "bones": [
                {"parent": b.parent, "child": b.child, "status": b.status.value,
                 "coverage": b.coverage, "note": b.note}
                for b in self.bones
            ],
            "unexplained": [{"bbox": list(r.bbox), "note": r.note} for r in self.unexplained],
            "notes": self.notes,
            "needs_review": self.needs_review,
            "details": self.details,
        }  # fmt: skip


class LimbValidator(Protocol):
    name: str

    def validate(self, ctx: ValidationContext) -> ValidationReport: ...


class PassthroughValidator:
    """Default: no checks. Leaves every status as the pose stage set it."""

    name = "passthrough"

    def validate(self, ctx: ValidationContext) -> ValidationReport:
        return ValidationReport(
            self.name,
            validated=False,
            notes=[
                "No limb validation is active; the skeleton is exactly the pose model's output."
            ],
        )


def apply_report(skeleton: Skeleton, report: ValidationReport) -> Skeleton:
    """Return a copy of ``skeleton`` with the validator's statuses applied."""
    out = skeleton.copy()
    for name, a in report.joints.items():
        j = out.joint(name)
        if j.status is JointStatus.USER_CONFIRMED:
            continue
        j.status, j.note = a.status, a.note
    return out


def confirm(skeleton: Skeleton, names: list[str] | None = None) -> Skeleton:
    """The child reviewed the joints (all of them when ``names`` is None): mark them confirmed."""
    out = skeleton.copy()
    for j in out.joints:
        if names is None or j.name in names:
            j.status = JointStatus.USER_CONFIRMED
    return out


def binding_blockers(skeleton: Skeleton) -> list[str]:
    """Joints that must be resolved by the child before the mesh can be bound."""
    return [j.name for j in skeleton.joints if j.status is JointStatus.ABSENT]
