"""Shared fixtures.

``FakePoseEstimator`` is a TEST DOUBLE standing in for Meta's TorchServe pose model. Tests that
use it prove Doodlio's plumbing (framing, skeleton conversion, API, bundle), NOT that Meta's
model detects anything. Real inference is covered by tests marked ``needs_torchserve``.
"""

from __future__ import annotations

import io
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from doodlio.pipeline.pose import PoseResult
from doodlio.pipeline.service import PipelineService
from doodlio.pipeline.settings import Settings
from doodlio.synth import Spec, render

AD_ROOT = os.environ.get("DOODLIO_AD_ROOT")
AD_PYTHON = os.environ.get("DOODLIO_AD_PYTHON")


def standing_keypoints(n: int, jitter: float = 0.0) -> np.ndarray:
    """17 COCO keypoints of a person standing in the middle of an n x n frame (fake data)."""
    f = np.array(
        [
            (0.50, 0.18), (0.48, 0.16), (0.52, 0.16), (0.46, 0.18), (0.54, 0.18),  # nose, eyes, ears  # noqa: E501
            (0.42, 0.30), (0.58, 0.30), (0.34, 0.42), (0.66, 0.42), (0.30, 0.54), (0.70, 0.54),
            (0.45, 0.55), (0.55, 0.55), (0.44, 0.72), (0.56, 0.72), (0.43, 0.90), (0.57, 0.90),
        ]
    )  # fmt: skip
    return f * n + jitter


class FakePoseEstimator:
    name = "fake-test-double"

    def __init__(self, keypoints: np.ndarray | None = None, scores: np.ndarray | None = None):
        self.keypoints, self.scores = keypoints, scores
        self.calls: list[bytes] = []
        self.error: Exception | None = None

    def estimate(self, png: bytes) -> PoseResult:
        self.calls.append(png)
        if self.error:
            raise self.error
        n = Image.open(io.BytesIO(png)).width
        kp = self.keypoints if self.keypoints is not None else standing_keypoints(n)
        sc = self.scores if self.scores is not None else np.full(17, 0.9)
        return PoseResult(kp, sc)

    def health(self) -> dict:
        return {"estimator": self.name, "reachable": True, "model_loaded": True, "detail": "fake"}


class StubMesher:
    """TEST DOUBLE for Meta's mesh builder: a regular grid over the bundle, every triangle bound to
    the nearest bone by joint position. Proves the job plumbing and drawing, NOT Meta's mesh. The
    real one is covered by ``test_mesh_meta.py`` (marker meta_render)."""

    def __init__(self, fail: str | None = None):
        self.fail, self.calls = fail, 0

    def status(self):
        return {"available": True, "problems": [], "motions": ["dab"]}

    def build(self, bundle_dir, out_json):
        import yaml

        from doodlio.pipeline.mesh import Mesh, MeshFailed

        self.calls += 1
        if self.fail:
            raise MeshFailed(self.fail, code="mesh_stub_failure")
        cfg = yaml.safe_load((bundle_dir / "char_cfg.yaml").read_text())
        w, h = cfg["width"], cfg["height"]
        n = 8
        gx, gy = np.meshgrid(np.linspace(0, w - 1, n), np.linspace(0, h - 1, n))
        v = np.stack([gx.ravel(), gy.ravel()], 1)
        tris = []
        for r in range(n - 1):
            for c in range(n - 1):
                a = r * n + c
                tris += [[a, a + 1, a + n], [a + 1, a + n + 1, a + n]]
        joints = [
            {"name": j["name"], "parent": j["parent"], "x": j["loc"][0], "y": j["loc"][1]}
            for j in cfg["skeleton"]
        ]
        bones = [j for j in joints if j["parent"]]
        bone = []
        for t in tris:
            c = v[t].mean(0)
            bone.append(
                min(bones, key=lambda j: (j["x"] - c[0]) ** 2 + (j["y"] - c[1]) ** 2)["name"]
            )
        out_json.write_text("{}")
        return Mesh((w, h), v, np.array(tris), bone, [], joints, 1)


def drawing_png(spec: Spec | None = None, size: int = 700) -> bytes:
    """A synthetic child-style drawing as PNG bytes (the same generator the old tests use)."""
    arr = render(spec or Spec("dress", 2, 2, seed=5), size)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "PNG")
    return buf.getvalue()


def tight_transform(session: dict, zoom: float = 1.3) -> dict:
    """Frame for the synthetic drawing with the paper's edge outside the frame.

    Meta's segmentation floods in from the frame border, so a frame that still contains the
    paper's edge turns the whole sheet into the "character". Zoom 1.3 about the centre keeps the
    whole figure and drops the edge for the synthetic drawings (see test_meta_segment).
    """
    t, (w, h), n = session["default_transform"], session["working_size"], session["frame_size"]
    sc = t["scale"] * zoom
    return {"scale": sc, "tx": n / 2 - w / 2 * sc, "ty": n / 2 - h / 2 * sc}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        ad_root=Path(AD_ROOT) if AD_ROOT else None,
        ad_python=Path(AD_PYTHON) if AD_PYTHON else None,
    )


@pytest.fixture
def fake_pose() -> FakePoseEstimator:
    return FakePoseEstimator()


@pytest.fixture
def service(settings, fake_pose) -> PipelineService:
    return PipelineService(settings, fake_pose)


@pytest.fixture
def client(service):
    from fastapi.testclient import TestClient

    from doodlio.api import app
    from doodlio.api_v2 import get_service

    app.dependency_overrides[get_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()
