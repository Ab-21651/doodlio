"""Real inference: Meta's pretrained pose estimator on drawings, through Doodlio's client.

Skipped unless a TorchServe with ``drawn_humanoid_pose_estimator`` answers at
DOODLIO_TORCHSERVE_URL (default http://127.0.0.1:8080) AND DOODLIO_AD_ROOT points at a Meta
checkout (its sample characters are the oracle). Needs Docker; run on a machine that has it.

First real run (2026-10-10, CPU TorchServe on the Victus 15), error as a fraction of the image
diagonal: char1 median 0.004 / max 0.014, char2 0.008 / 0.012, char3 0.007 / 0.012. The limits
below are set with headroom above that. Caveat: Meta's annotations probably came from this same
model, so this checks Doodlio's client + coordinate mapping against Meta's output, not accuracy
on arbitrary drawings.
"""

import io
import os
from pathlib import Path

import numpy as np
import pytest
import yaml
from PIL import Image

from doodlio.pipeline import framing
from doodlio.pipeline.ingest import ingest
from doodlio.pipeline.pose import TorchServePoseEstimator
from doodlio.pipeline.settings import Settings
from doodlio.pipeline.skeleton import Skeleton

AD_ROOT = os.environ.get("DOODLIO_AD_ROOT")
s = Settings.from_env()
est = TorchServePoseEstimator(s.torchserve_url, s.torchserve_management_url, s.pose_model, 120)


def _live() -> bool:
    h = est.health()
    return bool(h["reachable"] and h["model_loaded"])


pytestmark = [
    pytest.mark.needs_torchserve,
    pytest.mark.skipif(not AD_ROOT, reason="set DOODLIO_AD_ROOT (Meta checkout)"),
    pytest.mark.skipif(not _live(), reason="TorchServe with the pose model is not reachable"),
]


@pytest.mark.parametrize("char", ["char1", "char2", "char3"])
def test_model_matches_metas_own_annotations(char):
    d = Path(AD_ROOT) / "examples" / "characters" / char
    cfg = yaml.safe_load((d / "char_cfg.yaml").read_text())
    buf = io.BytesIO()
    Image.open(d / "texture.png").save(buf, "PNG")
    work = ingest(buf.getvalue(), s).working
    n = s.frame_size
    t = framing.default_transform(work.size, n)
    framed = framing.render_frame(work, t, n)
    out = io.BytesIO()
    framed.save(out, "PNG")
    sk = Skeleton.from_keypoints(*_unpack(est.estimate(out.getvalue())), n, n)
    sk.clamp_inside()
    ref = {j["name"]: j["loc"] for j in cfg["skeleton"]}
    diag = float(np.hypot(*work.size))
    errs = []
    for j in sk.joints:
        x_work, y_work = (j.x - t.tx) / t.scale, (j.y - t.ty) / t.scale  # frame -> texture px
        scale_ref = work.size[0] / cfg["width"]
        rx, ry = ref[j.name][0] * scale_ref, ref[j.name][1] * scale_ref
        errs.append(np.hypot(x_work - rx, y_work - ry) / diag)
    assert np.median(errs) < 0.02, errs
    assert max(errs) < 0.05, errs


def _unpack(r):
    return r.keypoints, r.scores
