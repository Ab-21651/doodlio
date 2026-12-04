"""The limb-check validator: flags a drawing for another look, never blocks, never crashes."""

from __future__ import annotations

import numpy as np
import pytest

from doodlio.pipeline import framing
from doodlio.pipeline.limb_features import part_features
from doodlio.pipeline.limb_model import Forest, LimbModel
from doodlio.pipeline.pose_ink_validator import PoseInkValidator, build_validator
from doodlio.pipeline.service import PipelineService
from doodlio.pipeline.settings import Settings
from doodlio.pipeline.skeleton import Skeleton
from doodlio.pipeline.validation import PassthroughValidator, ValidationContext

from .conftest import FakePoseEstimator
from .test_limb_features import figure
from .test_validation import drawing_png, tight_transform


def model(p_missing: float, p_extra: float) -> LimbModel:
    """A model whose forests answer the same probability whatever the features are."""
    names = sorted(part_features(*figure())["head"])

    def leaf(p: float) -> Forest:
        return Forest.from_json(
            [{"feature": [-1], "threshold": [0.0], "left": [-1], "right": [-1], "p": [p]}]
        )

    return LimbModel(names, leaf(p_missing), leaf(p_extra), (0.5, 0.5), {})


def ctx_for(img, kp, keypoints=True) -> ValidationContext:
    mask = np.zeros(img.shape[:2], np.uint8)
    mask[(img.min(axis=2) < 100)] = 255
    sk = Skeleton.from_keypoints(kp[:, :2], kp[:, 2], img.shape[1], img.shape[0])
    return ValidationContext(img, mask, sk, img.shape[0], keypoints=kp if keypoints else None)


def test_flags_when_a_forest_says_so_and_changes_no_joint():
    img, kp = figure()
    rep = PoseInkValidator(model(0.9, 0.1)).validate(ctx_for(img, kp))
    assert rep.validated and rep.needs_review and rep.joints == {} and not rep.unexplained
    assert rep.details["p_missing"] == pytest.approx(0.9)
    assert rep.to_dict()["needs_review"] is True


def test_leaves_a_fine_drawing_alone():
    img, kp = figure()
    rep = PoseInkValidator(model(0.1, 0.1)).validate(ctx_for(img, kp))
    assert rep.validated and not rep.needs_review and rep.notes == []


def test_without_keypoint_scores_it_steps_aside():
    img, kp = figure()
    rep = PoseInkValidator(model(0.9, 0.9)).validate(ctx_for(img, kp, keypoints=False))
    assert not rep.validated and not rep.needs_review


def test_a_crash_inside_the_check_does_not_break_the_pipeline():
    img, kp = figure()
    bad = model(0.9, 0.9)
    bad.features = ["no_such_feature"]
    rep = PoseInkValidator(bad).validate(ctx_for(img, kp))
    assert not rep.validated and not rep.needs_review and "skipped" in rep.notes[0]


def test_other_frame_sizes_are_rescaled():
    import cv2

    img, kp = figure()
    small = cv2.resize(img, (500, 500), interpolation=cv2.INTER_AREA)
    kp2 = kp.copy()
    kp2[:, :2] *= 0.5
    rep = PoseInkValidator(model(0.9, 0.1)).validate(ctx_for(small, kp2))
    assert rep.validated and rep.needs_review


def test_the_bundled_model_runs_on_a_drawn_figure():
    img, kp = figure()
    rep = build_validator(Settings(limb_model="")).validate(ctx_for(img, kp))
    assert rep.validated and isinstance(rep.needs_review, bool)
    assert set(rep.details) == {"p_missing", "p_extra", "thresholds"}


def test_build_validator_choices(tmp_path):
    assert isinstance(build_validator(Settings(limb_model="")), PoseInkValidator)
    assert isinstance(build_validator(Settings(limb_model="off")), PassthroughValidator)
    assert isinstance(
        build_validator(Settings(limb_model=str(tmp_path / "gone.json"))), PassthroughValidator
    )  # unreadable model: carry on without the check
    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert isinstance(build_validator(Settings(limb_model=str(broken))), PassthroughValidator)


def test_pipeline_exposes_the_flag_and_never_blocks_the_mesh(settings):
    validator = PoseInkValidator(model(0.9, 0.9))
    svc = PipelineService(settings, FakePoseEstimator(), validator=validator)
    sess = svc.create_session(drawing_png())
    svc.set_frame(sess["id"], framing.FrameTransform(**tight_transform(sess)))
    state = svc.process(sess["id"])
    assert state["validation"]["needs_review"] is True
    assert state["blockers"] == []  # nothing is marked absent, so the child can simply continue
    assert svc.health()["validator"] == "pose-ink-forest"
    assert svc.build_bundle(sess["id"]).directory.exists()
