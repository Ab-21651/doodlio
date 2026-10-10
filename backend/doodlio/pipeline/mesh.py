"""Meta's mesh over the drawn body: build it (Meta's code, in its own env) and draw it for review.

Same split as ``render.py``: the mesh and the bone binding come from ``AnimatedDrawing`` running in
a subprocess with the AnimatedDrawings Python; this module only runs it, validates the result and
draws pictures. It stops at the bound mesh: nothing is posed or animated.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .errors import PipelineError
from .render import RenderRunner, retarget_for

WORKER = Path(__file__).with_name("mesh_worker.py")
# The constructor needs *a* motion + retarget config; they do not affect the mesh or the binding.
PREFERRED_MOTION = "dab"


class MeshFailed(PipelineError):
    code = "mesh_failed"
    status = 500


@dataclass(frozen=True)
class Mesh:
    size: tuple[int, int]  # bundle texture (width, height)
    vertices: np.ndarray  # n x 2, bundle pixels, y down
    triangles: np.ndarray  # m x 3 vertex indices
    bone: list[str]  # m bone names (child joint of the bone)
    unbound: list[int]  # triangle indices no bone reaches
    joints: list[dict]  # name, parent, x, y in bundle pixels
    mask_islands: int

    @classmethod
    def from_json(cls, d: dict) -> Mesh:
        v = np.asarray(d["vertices"], dtype=float).reshape(-1, 2)
        t = np.asarray(d["triangles"], dtype=int).reshape(-1, 3)
        if len(t) == 0 or len(t) != len(d["bone"]) or t.max() >= len(v) or t.min() < 0:
            raise MeshFailed("Meta's mesh came back malformed.", code="mesh_malformed")
        return cls(
            tuple(d["size"]), v, t, list(d["bone"]), list(d["unbound"]), d["joints"],
            int(d["mask_islands"]),
        )  # fmt: skip

    def summary(self) -> dict:
        per_bone = Counter(b for i, b in enumerate(self.bone) if i not in set(self.unbound))
        bones = [j["name"] for j in self.joints if j["parent"] is not None]
        return {
            "vertices": len(self.vertices),
            "triangles": len(self.triangles),
            "triangles_per_bone": {b: per_bone.get(b, 0) for b in bones},
            "bones_without_triangles": [b for b in bones if per_bone.get(b, 0) == 0],
            "unbound_triangles": len(self.unbound),
            "mask_islands": self.mask_islands,
            "size": list(self.size),
        }


def _palette(names: list[str]) -> dict[str, tuple[int, int, int]]:
    """A distinct RGB colour per bone (evenly spaced hues)."""
    out = {}
    for i, n in enumerate(names):
        hsv = np.uint8([[[round(179 * i / max(len(names), 1)), 200, 235]]])
        out[n] = tuple(int(c) for c in cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)[0, 0])
    return out


def _skeleton(img: np.ndarray, joints: list[dict], scale: float) -> None:
    pt = {j["name"]: (round(j["x"] * scale), round(j["y"] * scale)) for j in joints}
    for j in joints:
        if j["parent"]:
            cv2.line(img, pt[j["parent"]], pt[j["name"]], (40, 40, 40), 3, cv2.LINE_AA)
    for j in joints:
        cv2.circle(img, pt[j["name"]], 7, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(img, pt[j["name"]], 5, (255, 79, 154), -1, cv2.LINE_AA)


def draw_wireframe(texture_rgb: np.ndarray, mesh: Mesh) -> np.ndarray:
    """The mesh edges over the drawing, with the skeleton on top."""
    img = texture_rgb.copy()
    v = np.round(mesh.vertices).astype(np.int32)
    cv2.polylines(img, [v[t].reshape(-1, 1, 2) for t in mesh.triangles], True, (20, 90, 200), 1,
                  cv2.LINE_AA)  # fmt: skip
    _skeleton(img, mesh.joints, 1.0)
    return img


def draw_binding(texture_rgb: np.ndarray, mesh: Mesh) -> np.ndarray:
    """Each triangle tinted by the bone it is bound to; unbound triangles are hatched grey."""
    names = [j["name"] for j in mesh.joints if j["parent"] is not None]
    colors = _palette(names)
    base = texture_rgb.copy()
    fill = texture_rgb.copy()
    v = np.round(mesh.vertices).astype(np.int32)
    unbound = set(mesh.unbound)
    for k, t in enumerate(mesh.triangles):
        col = (128, 128, 128) if k in unbound else colors.get(mesh.bone[k], (0, 0, 0))
        cv2.fillConvexPoly(fill, v[t], col, cv2.LINE_AA)
    img = cv2.addWeighted(fill, 0.55, base, 0.45, 0)
    cv2.polylines(img, [v[t].reshape(-1, 1, 2) for t in mesh.triangles], True, (255, 255, 255), 1,
                  cv2.LINE_AA)  # fmt: skip
    _skeleton(img, mesh.joints, 1.0)
    return img


@dataclass(frozen=True)
class MeshRunner:
    renderer: RenderRunner

    def status(self) -> dict:
        return self.renderer.status()

    def build(self, bundle_dir: Path, out_json: Path) -> Mesh:
        st = self.status()
        if not st["available"]:
            raise MeshFailed(
                "Meta's mesh builder is not set up: " + "; ".join(st["problems"]),
                code="mesher_unavailable",
            )
        s, root = self.renderer.settings, self.renderer.settings.ad_root
        assert root is not None
        motion = PREFERRED_MOTION if PREFERRED_MOTION in st["motions"] else st["motions"][0]
        args = {
            "char_cfg": str(Path(bundle_dir, "char_cfg.yaml").resolve()),
            "motion_cfg": str(root / "examples" / "config" / "motion" / f"{motion}.yaml"),
            "retarget_cfg": str(
                root / "examples" / "config" / "retarget" / f"{retarget_for(motion)}.yaml"
            ),
            "out": str(out_json.resolve()),
        }
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": os.environ.get("HOME", ""),
            "TQDM_DISABLE": "1",
            "PYTHONNOUSERSITE": "1",
        }
        out_json.unlink(missing_ok=True)
        try:
            p = subprocess.run(  # noqa: S603
                [str(s.ad_python), "-I", str(WORKER), json.dumps(args)],
                capture_output=True,
                text=True,
                timeout=s.render_timeout_s,
                env=env,
                cwd=str(bundle_dir),
            )
        except subprocess.TimeoutExpired as exc:
            raise MeshFailed("Building the mesh took too long.", code="mesh_timeout") from exc
        if p.returncode != 0 or not out_json.exists():
            raise MeshFailed(f"Meta's mesh builder failed: {(p.stderr or p.stdout)[-600:]}")
        return Mesh.from_json(json.loads(out_json.read_text()))
