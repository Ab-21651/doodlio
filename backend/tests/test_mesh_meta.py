"""Real Meta mesh + bone binding on a Doodlio-built bundle (no animation, no OpenGL).

Needs DOODLIO_AD_ROOT and DOODLIO_AD_PYTHON; skipped otherwise. As in ``test_render_meta.py`` the
joints come from ``standing_keypoints`` (hand-placed), so this checks the mesh Meta builds over
the mask and Doodlio's reading of it, not the pose model.

The coordinate check is the important one: Meta stores the character rotated and flipped, and the
back-mapping to image pixels (``x = v0 * dim``, ``y = height - 1 - v1 * dim``) is derived by us. If
it were wrong (a flipped axis, say) the rasterised mesh would not overlap the mask.
"""

import cv2
import numpy as np
import pytest
import yaml
from PIL import Image

from doodlio.pipeline.mesh import MeshRunner, draw_binding, draw_wireframe
from doodlio.pipeline.render import RenderRunner
from tests.conftest import AD_PYTHON, AD_ROOT, drawing_png, tight_transform

pytestmark = [
    pytest.mark.meta_render,
    pytest.mark.skipif(
        not (AD_ROOT and AD_PYTHON), reason="set DOODLIO_AD_ROOT and DOODLIO_AD_PYTHON"
    ),
]


@pytest.fixture
def built(client, service):
    s = client.post(
        "/api/v2/sessions", files={"file": ("d.png", drawing_png(), "image/png")}
    ).json()
    sid = s["id"]
    client.put(f"/api/v2/sessions/{sid}/frame", json=tight_transform(s))
    assert client.post(f"/api/v2/sessions/{sid}/process").status_code == 200
    client.put(f"/api/v2/sessions/{sid}/skeleton", json={"confirm_all": True})
    info = service.build_bundle(sid)
    mesh = MeshRunner(RenderRunner(service.settings)).build(
        info.directory, service.store.path(sid) / "mesh.json"
    )
    return info.directory, mesh


def test_mesh_covers_the_mask_in_image_coordinates(built):
    bundle, mesh = built
    mask = np.asarray(Image.open(bundle / "mask.png").convert("L")) > 127
    h, w = mask.shape
    assert tuple(mesh.size) == (w, h)
    v = np.round(mesh.vertices).astype(np.int32)
    assert v[:, 0].min() >= 0 and v[:, 0].max() <= w and v[:, 1].min() >= 0 and v[:, 1].max() <= h
    raster = np.zeros((h, w), np.uint8)
    for t in mesh.triangles:
        cv2.fillConvexPoly(raster, v[t], 1)
    raster = raster > 0
    iou = (raster & mask).sum() / (raster | mask).sum()
    assert iou > 0.9, f"mesh and mask barely overlap (IoU {iou:.2f}): wrong coordinate mapping?"
    # and a deliberately wrong mapping must NOT pass, or the check above proves nothing
    flipped = np.zeros((h, w), np.uint8)
    for t in mesh.triangles:
        cv2.fillConvexPoly(flipped, np.stack([v[t][:, 0], h - 1 - v[t][:, 1]], 1), 1)
    wrong = ((flipped > 0) & mask).sum() / ((flipped > 0) | mask).sum()
    assert wrong < iou - 0.1


def test_every_bone_has_triangles_and_joints_match_the_bundle(built):
    bundle, mesh = built
    cfg = yaml.safe_load((bundle / "char_cfg.yaml").read_text())
    assert [j["name"] for j in mesh.joints] == [j["name"] for j in cfg["skeleton"]]
    for mj, cj in zip(mesh.joints, cfg["skeleton"], strict=True):
        assert [mj["x"], mj["y"]] == cj["loc"]  # the joints are the ones Doodlio wrote
    s = mesh.summary()
    # The hand-placed fake joints do not follow the synthetic drawing's thin limbs, so some bones
    # legitimately get no triangles. That is reported, not hidden; the real garlic run (pose model
    # joints) has all 15 bones bound. Here we only require that the report adds up and is mostly
    # populated.
    assert len(s["bones_without_triangles"]) <= 8
    assert set(s["bones_without_triangles"]) <= set(s["triangles_per_bone"])
    assert all(s["triangles_per_bone"][b] == 0 for b in s["bones_without_triangles"])
    assert s["triangles"] == sum(s["triangles_per_bone"].values()) + s["unbound_triangles"]
    assert s["unbound_triangles"] <= 0.01 * s["triangles"]


def test_overlay_images_are_drawn_in_texture_space(built):
    bundle, mesh = built
    tex = np.asarray(Image.open(bundle / "texture.png").convert("RGB"))
    for img in (draw_wireframe(tex, mesh), draw_binding(tex, mesh)):
        assert img.shape == tex.shape and (img != tex).any()
