"""Real Meta mesh / ARAP / retarget / render on a Doodlio-built bundle.

Needs DOODLIO_AD_ROOT (AnimatedDrawings checkout) and DOODLIO_AD_PYTHON (its Python env) plus
libosmesa6. Skipped otherwise. NOTE: the joints here come from ``standing_keypoints`` (fake,
hand-placed), so this proves Doodlio's bundle is accepted and animated by Meta's renderer. It
does not prove Meta's pose model locates joints on a drawing.
"""

import io

import numpy as np
import pytest
from PIL import Image

from doodlio.pipeline.render import RenderRunner
from tests.conftest import AD_PYTHON, AD_ROOT, drawing_png, tight_transform

pytestmark = [
    pytest.mark.meta_render,
    pytest.mark.skipif(
        not (AD_ROOT and AD_PYTHON), reason="set DOODLIO_AD_ROOT and DOODLIO_AD_PYTHON"
    ),
]


def test_meta_renders_a_doodlio_bundle_to_an_animated_gif(service):
    from fastapi.testclient import TestClient

    from doodlio.api import app
    from doodlio.api_v2 import get_service

    service.runner = RenderRunner(service.settings)
    app.dependency_overrides[get_service] = lambda: service
    try:
        c = TestClient(app)
        s = c.post("/api/v2/sessions", files={"file": ("d.png", drawing_png(), "image/png")}).json()
        sid = s["id"]
        c.put(f"/api/v2/sessions/{sid}/frame", json=tight_transform(s))
        assert c.post(f"/api/v2/sessions/{sid}/process").status_code == 200
        c.put(f"/api/v2/sessions/{sid}/skeleton", json={"confirm_all": True})
        r = c.post(f"/api/v2/sessions/{sid}/animate", json={"motion": "dab"})
        assert r.status_code == 202, r.text
        service._pool.shutdown(wait=True)
        state = c.get(f"/api/v2/sessions/{sid}/animation").json()
        assert state["status"] == "done", state
        gif = Image.open(io.BytesIO(c.get(f"/api/v2/sessions/{sid}/files/animation.gif").content))
        assert gif.n_frames > 10
        frames = []
        for i in (0, gif.n_frames // 3, 2 * gif.n_frames // 3):
            gif.seek(i)
            frames.append(np.asarray(gif.convert("RGB"), dtype=np.int16))
        # the character really moves: later frames differ from the first
        assert (
            np.abs(frames[1] - frames[0]).mean() > 0.05
            or np.abs(frames[2] - frames[0]).mean() > 0.05
        )
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "motion", ["dab", "jesse_dance", "jumping", "jumping_jacks", "wave_hello", "zombie"]
)
def test_every_motion_uses_a_retarget_config_that_matches_its_bvh_skeleton(motion):
    """Cheap guard for the bug that made jumping_jacks fail: a motion's BVH must contain every
    joint its retarget config names (else Meta raises "'RightArm' is not in list")."""
    import re
    from pathlib import Path

    import yaml

    from doodlio.pipeline.render import retarget_for

    class Loader(yaml.SafeLoader):  # Meta's configs contain python tuples; stay safe otherwise
        pass

    Loader.add_constructor(
        "tag:yaml.org,2002:python/tuple", lambda ld, node: tuple(ld.construct_sequence(node))
    )
    root = Path(AD_ROOT)
    mcfg = yaml.load((root / "examples/config/motion" / f"{motion}.yaml").read_text(), Loader)  # noqa: S506
    rcfg = yaml.load(  # noqa: S506
        (root / "examples/config/retarget" / f"{retarget_for(motion)}.yaml").read_text(), Loader
    )
    bvh = (root / mcfg["filepath"]).read_text(errors="ignore").split("MOTION")[0]
    have = set(re.findall(r"(?:ROOT|JOINT)\s+(\S+)", bvh))
    need = {j for g in rcfg["bvh_projection_bodypart_groups"] for j in g["bvh_joint_names"]}
    assert need <= have, f"{motion}: retarget needs joints missing from the BVH: {need - have}"
