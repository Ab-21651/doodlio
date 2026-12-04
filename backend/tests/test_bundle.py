"""Bundle writer: the files Meta's renderer reads (texture/mask/char_cfg)."""

import numpy as np
import pytest
import yaml
from PIL import Image

from doodlio.pipeline import meta_segment
from doodlio.pipeline.bundle import crop_box, write_bundle
from doodlio.pipeline.errors import SegmentationError
from doodlio.pipeline.skeleton import Skeleton
from tests.conftest import drawing_png, standing_keypoints


def framed_and_mask(n=1000):
    from doodlio.pipeline import framing
    from doodlio.pipeline.ingest import ingest
    from doodlio.pipeline.settings import Settings

    s = Settings(frame_size=n)
    work = ingest(drawing_png(size=800), s).working
    framed = framing.render_frame(work, framing.default_transform(work.size, n), n)
    rgb = np.asarray(framed.convert("RGB"))
    return rgb, meta_segment.segment(rgb)


def make_skeleton(n=1000):
    return Skeleton.from_keypoints(standing_keypoints(n), np.full(17, 0.9), n, n)


def test_bundle_has_meta_files_and_valid_cfg(tmp_path):
    rgb, mask = framed_and_mask()
    info = write_bundle(tmp_path / "b", rgb, mask, make_skeleton())
    for name in ("texture.png", "mask.png", "char_cfg.yaml", "joint_overlay.png", "bundle.json"):
        assert (tmp_path / "b" / name).exists(), name
    cfg = yaml.safe_load((tmp_path / "b" / "char_cfg.yaml").read_text())
    w, h = info.size
    assert cfg["width"] == w and cfg["height"] == h
    assert isinstance(cfg["width"], int) and isinstance(cfg["height"], int)  # Meta asserts int
    assert len(cfg["skeleton"]) == 16
    for j in cfg["skeleton"]:
        x, y = j["loc"]
        assert 0 <= x < w and 0 <= y < h  # Meta asserts this too
    tex, msk = Image.open(tmp_path / "b" / "texture.png"), Image.open(tmp_path / "b" / "mask.png")
    assert tex.size == msk.size == (w, h) and tex.mode == "RGBA" and msk.mode == "L"


def test_crop_contains_mask_and_joints():
    rgb, mask = framed_and_mask()
    sk = make_skeleton()
    x0, y0, x1, y1 = crop_box(mask, sk)
    ys, xs = np.nonzero(mask)
    assert x0 <= xs.min() and x1 > xs.max() and y0 <= ys.min() and y1 > ys.max()
    assert all(x0 <= j.x < x1 and y0 <= j.y < y1 for j in sk.joints)


def test_empty_mask_refused(tmp_path):
    rgb, _ = framed_and_mask()
    with pytest.raises(SegmentationError) as e:
        write_bundle(tmp_path / "b", rgb, np.zeros(rgb.shape[:2], np.uint8), make_skeleton())
    assert e.value.code == "mask_empty"


def test_size_mismatch_refused(tmp_path):
    rgb, mask = framed_and_mask()
    with pytest.raises(SegmentationError) as e:
        write_bundle(tmp_path / "b", rgb, mask[:-1], make_skeleton())
    assert e.value.code == "mask_size_mismatch"
