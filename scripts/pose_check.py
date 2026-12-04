"""Smoke-test the REAL pose service on one image and save a joint overlay.

    PYTHONPATH=backend python scripts/pose_check.py drawing.png overlay.png

The image goes through the same ingest -> frame -> Meta pose model -> skeleton path the app
uses, with the default (whole image) framing. Needs TorchServe running (see README).
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from doodlio.pipeline import framing
from doodlio.pipeline.bundle import draw_overlay
from doodlio.pipeline.ingest import ingest
from doodlio.pipeline.pose import TorchServePoseEstimator
from doodlio.pipeline.settings import Settings
from doodlio.pipeline.skeleton import Skeleton


def main(src: str, dst: str) -> int:
    s = Settings.from_env()
    est = TorchServePoseEstimator(
        s.torchserve_url, s.torchserve_management_url, s.pose_model, s.pose_timeout_s,
        s.allow_remote_pose,
    )  # fmt: skip
    print("health:", est.health())
    work = ingest(Path(src).read_bytes(), s).working
    n = s.frame_size
    framed = framing.render_frame(work, framing.default_transform(work.size, n), n)
    buf = io.BytesIO()
    framed.save(buf, "PNG")
    res = est.estimate(buf.getvalue())
    sk = Skeleton.from_keypoints(res.keypoints, res.scores, n, n)
    sk.clamp_inside()
    for j in sk.joints:
        print(f"{j.name:15s} x={j.x:7.1f} y={j.y:7.1f} conf={j.confidence} {j.status}")
    Image.fromarray(draw_overlay(np.asarray(framed), sk)).save(dst)
    print("wrote", dst)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
