"""Pose keypoints -> Meta skeleton. Checked against Meta's own sample annotations."""

import os
from pathlib import Path

import numpy as np
import pytest
import yaml

from doodlio.pipeline.errors import SkeletonError
from doodlio.pipeline.skeleton import JOINT_NAMES, Joint, JointStatus, Skeleton
from tests.conftest import standing_keypoints

AD_ROOT = os.environ.get("DOODLIO_AD_ROOT")


def make(n=1000, scores=True):
    kp = standing_keypoints(n)
    return kp, Skeleton.from_keypoints(kp, np.full(17, 0.8) if scores else None, n, n)


def test_joint_layout_matches_meta_example_annotations():
    _, sk = make()
    assert [j.name for j in sk.joints] == list(JOINT_NAMES) and len(sk.joints) == 16
    assert sk.joints[0].parent is None
    assert len(sk.bones) == 15


@pytest.mark.skipif(not AD_ROOT, reason="DOODLIO_AD_ROOT (Meta checkout) not set")
def test_names_parents_and_order_equal_metas_sample_char_cfg():
    for c in ("char1", "char3"):
        ref = yaml.safe_load(
            (Path(AD_ROOT) / "examples/characters" / c / "char_cfg.yaml").read_text()
        )
        _, sk = make()
        cfg, _ = sk.to_char_cfg()
        assert [(j["name"], j["parent"]) for j in cfg["skeleton"]] == [
            (j["name"], j["parent"]) for j in ref["skeleton"]
        ]
        assert set(cfg) == set(ref) == {"skeleton", "height", "width"}


def test_mapping_follows_metas_script():
    kp, sk = make()
    mid = lambda a, b: (kp[a] + kp[b]) / 2  # noqa: E731
    assert np.allclose([sk.joint("root").x, sk.joint("root").y], mid(11, 12))
    assert np.allclose([sk.joint("torso").x, sk.joint("torso").y], mid(5, 6))
    assert np.allclose([sk.joint("neck").x, sk.joint("neck").y], kp[0])
    for name, idx in [("right_shoulder", 6), ("left_elbow", 7), ("right_hand", 10),
                      ("left_hip", 11), ("right_knee", 14), ("left_foot", 15)]:  # fmt: skip
        assert np.allclose([sk.joint(name).x, sk.joint(name).y], kp[idx]), name


def test_confidence_is_carried_and_derived_joints_take_the_minimum():
    kp = standing_keypoints(1000)
    sc = np.full(17, 0.9)
    sc[11] = 0.2
    sk = Skeleton.from_keypoints(kp, sc, 1000, 1000)
    assert sk.joint("root").confidence == pytest.approx(0.2)
    assert sk.joint("left_elbow").confidence == pytest.approx(0.9)
    assert sk.joint("root").source == "derived" and sk.joint("neck").source == "model"


def test_no_scores_means_no_confidence():
    _, sk = make(scores=False)
    assert all(j.confidence is None for j in sk.joints)


@pytest.mark.parametrize("bad", [np.zeros((16, 2)), np.full((17, 2), np.nan), np.zeros((17, 5))])
def test_malformed_keypoints_rejected(bad):
    with pytest.raises(SkeletonError):
        Skeleton.from_keypoints(bad, None, 100, 100)


def test_char_cfg_is_int_and_strictly_inside_image():
    kp = standing_keypoints(1000)
    kp[10] = (1000.0, -5.0)  # model put the right hand off the frame
    sk = Skeleton.from_keypoints(kp, None, 1000, 1000)
    cfg, notes = sk.to_char_cfg()
    hand = next(j for j in cfg["skeleton"] if j["name"] == "right_hand")
    assert hand["loc"] == [999, 0] and notes
    for j in cfg["skeleton"]:
        assert all(isinstance(v, int) for v in j["loc"])
        assert 0 <= j["loc"][0] < cfg["width"] and 0 <= j["loc"][1] < cfg["height"]


def test_clamp_inside_marks_uncertain():
    kp = standing_keypoints(1000)
    kp[9] = (-30.0, 500.0)
    sk = Skeleton.from_keypoints(kp, None, 1000, 1000)
    notes = sk.clamp_inside()
    j = sk.joint("left_hand")
    assert j.x == 0 and j.status is JointStatus.UNCERTAIN and notes


def test_move_marks_user_confirmed_and_rejects_outside():
    _, sk = make()
    sk.move("left_hand", 100, 200)
    j = sk.joint("left_hand")
    assert (j.x, j.y, j.status, j.source) == (100, 200, JointStatus.USER_CONFIRMED, "user")
    with pytest.raises(SkeletonError):
        sk.move("left_hand", 1000, 5)


def test_dict_roundtrip_keeps_status_and_confidence():
    _, sk = make()
    sk.joint("neck").status = JointStatus.UNCERTAIN
    again = Skeleton.from_dict(sk.to_dict())
    assert again.joint("neck").status is JointStatus.UNCERTAIN
    assert again.joint("neck").confidence == pytest.approx(0.8)


def test_wrong_layout_fails_validation():
    _, sk = make()
    sk.joints.append(Joint("extra", "root", 1, 1))
    with pytest.raises(SkeletonError):
        sk.validate()
