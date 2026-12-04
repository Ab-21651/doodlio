"""Phase 7: the integration point for the future limb-validation module (no algorithm yet)."""

import numpy as np
import pytest

from doodlio.pipeline import framing
from doodlio.pipeline.errors import PipelineError
from doodlio.pipeline.service import PipelineService
from doodlio.pipeline.skeleton import JointStatus, Skeleton
from doodlio.pipeline.validation import (
    BoneAssessment,
    JointAssessment,
    PassthroughValidator,
    ValidationContext,
    ValidationReport,
    apply_report,
    binding_blockers,
    confirm,
)
from tests.conftest import FakePoseEstimator, drawing_png, standing_keypoints, tight_transform


def ctx(n=1000):
    sk = Skeleton.from_keypoints(standing_keypoints(n), np.full(17, 0.9), n, n)
    return ValidationContext(np.full((n, n, 3), 255, np.uint8), np.zeros((n, n), np.uint8), sk, n)


def test_passthrough_changes_nothing_and_says_it_checked_nothing():
    c = ctx()
    rep = PassthroughValidator().validate(c)
    assert rep.validated is False and rep.joints == {}
    out = apply_report(c.skeleton, rep)
    assert [j.status for j in out.joints] == [JointStatus.OK] * 16


def test_context_carries_everything_a_validator_needs():
    c = ctx()
    assert c.image_rgb.shape == c.mask.shape + (3,)
    j = c.skeleton.joint("left_elbow")
    assert (j.x, j.y, j.confidence, j.status) == (
        pytest.approx(340),
        pytest.approx(420),
        0.9,
        JointStatus.OK,
    )
    assert c.skeleton.bones and c.frame_size == 1000


def test_all_four_statuses_can_be_applied_but_user_confirmed_is_never_overridden():
    c = ctx()
    c.skeleton.move("right_hand", 50, 50)  # child confirmed this one
    rep = ValidationReport(
        "toy",
        True,
        joints={
            "left_hand": JointAssessment(JointStatus.UNCERTAIN, "short bone"),
            "left_foot": JointAssessment(JointStatus.ABSENT, "no leg drawn"),
            "right_hand": JointAssessment(JointStatus.ABSENT, "should be ignored"),
            "neck": JointAssessment(JointStatus.OK),
        },
        bones=[BoneAssessment("left_elbow", "left_hand", JointStatus.UNCERTAIN, coverage=0.2)],
    )
    out = apply_report(c.skeleton, rep)
    st = {j.name: j.status for j in out.joints}
    assert st["left_hand"] is JointStatus.UNCERTAIN and st["left_foot"] is JointStatus.ABSENT
    assert st["right_hand"] is JointStatus.USER_CONFIRMED and st["neck"] is JointStatus.OK
    assert rep.to_dict()["bones"][0]["coverage"] == 0.2


def test_absent_blocks_binding_until_confirmed():
    c = ctx()
    out = apply_report(
        c.skeleton,
        ValidationReport("toy", True, joints={"left_foot": JointAssessment(JointStatus.ABSENT)}),
    )
    assert binding_blockers(out) == ["left_foot"]
    assert binding_blockers(confirm(out, ["left_foot"])) == []
    assert all(j.status is JointStatus.USER_CONFIRMED for j in confirm(out).joints)


class ToyValidator:
    """Stands in for the future validator: flags one joint absent and records what it received."""

    name = "toy"

    def __init__(self):
        self.seen: ValidationContext | None = None

    def validate(self, ctx):
        self.seen = ctx
        return ValidationReport(
            self.name, True, joints={"left_foot": JointAssessment(JointStatus.ABSENT, "toy")}
        )


def test_pipeline_calls_validator_between_skeleton_and_binding(settings):
    toy = ToyValidator()
    svc = PipelineService(settings, FakePoseEstimator(), validator=toy)
    sess = svc.create_session(drawing_png())
    sid = sess["id"]
    work = framing.FrameTransform(**tight_transform(sess))
    svc.set_frame(sid, work)
    state = svc.process(sid)
    # the validator saw the mask, image, skeleton (with confidence) and frame geometry
    assert toy.seen.mask.shape == (1000, 1000) and toy.seen.mask.any()
    assert toy.seen.skeleton.joint("neck").confidence == pytest.approx(0.9)
    assert toy.seen.transform["scale"] == pytest.approx(work.scale)
    # ...and its verdict is stored, exposed, and blocks binding until the child resolves it
    assert state["blockers"] == ["left_foot"]
    assert state["validation"]["validator"] == "toy"
    with pytest.raises(PipelineError) as e:
        svc.build_bundle(sid)
    assert e.value.code == "unresolved_joints" and e.value.status == 409
    svc.update_skeleton(sid, {}, confirm_all=True)
    assert svc.build_bundle(sid).directory.exists()
