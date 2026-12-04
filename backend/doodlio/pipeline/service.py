"""Orchestrates the stages for one session. The API layer is a thin wrapper around this."""

from __future__ import annotations

import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from . import bundle as bundle_mod
from . import framing, meta_segment
from .errors import (
    FrameError,
    NotFoundError,
    NotReadyError,
    PipelineError,
    SegmentationError,
    SkeletonError,
)
from .ingest import ingest
from .mesh import Mesh, MeshRunner, draw_binding, draw_wireframe
from .pose import PoseEstimator
from .render import RenderRunner
from .settings import Settings
from .skeleton import Skeleton
from .store import SessionStore, read_json, write_json
from .validation import (
    LimbValidator,
    PassthroughValidator,
    ValidationContext,
    apply_report,
    binding_blockers,
    confirm,
)

FILES = {
    "working.png", "framed.png", "mask.png", "overlay.png", "texture.png", "animation.gif",
    "mesh_overlay.png", "mesh_binding.png", "mesh.json",
}  # fmt: skip
# results that depend on the framing or the joints; deleted when either changes
MESH_RESULTS = ("mesh_state.json", "mesh.json", "mesh_overlay.png", "mesh_binding.png")


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class PipelineService:
    def __init__(
        self,
        settings: Settings,
        pose: PoseEstimator,
        validator: LimbValidator | None = None,
        runner: RenderRunner | None = None,
        mesher: MeshRunner | None = None,
    ):
        self.settings = settings
        self.store = SessionStore(settings)
        self.pose = pose
        self.validator = validator or PassthroughValidator()
        self.runner = runner or RenderRunner(settings)
        self.mesher = mesher or MeshRunner(self.runner)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="job")

    # ---- stage 1: ingest -------------------------------------------------------------------
    def create_session(self, data: bytes) -> dict:
        res = ingest(data, self.settings)  # raises InputError before anything is stored
        sid, d = self.store.create()
        (d / f"original.{res.original_ext}").write_bytes(res.original)
        res.working.save(d / "working.png")
        t = framing.default_transform(res.working.size, self.settings.frame_size)
        write_json(
            d / "session.json",
            {
                "original": {"ext": res.original_ext, "size": list(res.original_size),
                             "bytes": len(res.original)},
                "working_size": list(res.working.size),
                "transforms_applied": res.transforms,
                "created": time.time(),
            },
        )  # fmt: skip
        return {
            "id": sid,
            "working_size": list(res.working.size),
            "frame_size": self.settings.frame_size,
            "default_transform": t.to_dict(),
            "transforms_applied": res.transforms,
        }

    # ---- stage 2: framing ------------------------------------------------------------------
    def set_frame(self, sid: str, t: framing.FrameTransform) -> dict:
        d = self.store.path(sid)
        work = Image.open(d / "working.png")
        framed = framing.render_frame(work, t, self.settings.frame_size)
        report = framing.inspect_frame(framed)
        framed.save(d / "framed.png")
        write_json(d / "frame.json", {"transform": t.to_dict(), "report": report.to_dict()})
        for stale in (
            "mask.png",
            "skeleton.json",
            "overlay.png",
            "animation.json",
            "animation.gif",
            *MESH_RESULTS,
        ):
            (d / stale).unlink(
                missing_ok=True
            )  # the frame changed, so downstream results are stale
        return {
            "transform": t.to_dict(),
            "report": report.to_dict(),
            "can_continue": not report.empty and "background_in_frame" not in report.warnings,
        }

    # ---- stage 3: segmentation + pose + skeleton + validation -------------------------------
    def process(self, sid: str) -> dict:
        d = self.store.path(sid)
        if not (d / "frame.json").exists():
            raise NotReadyError("Position your drawing in the frame first.")
        fj = read_json(d / "frame.json")
        if fj["report"]["empty"]:
            raise FrameError("The frame has no drawing in it.", code="empty_frame")
        framed = Image.open(d / "framed.png").convert("RGB")
        rgb = np.asarray(framed)
        mask = meta_segment.segment(rgb)
        if meta_segment.mask_looks_like_background(mask):
            raise SegmentationError(
                "The cut-out covers the whole page instead of the character. Zoom in so the "
                "edge of the paper is outside the frame and only the character is inside.",
                code="mask_is_background",
            )
        est = self.pose.estimate(_png(framed))  # Meta's pretrained pose estimator
        n = self.settings.frame_size
        sk = Skeleton.from_keypoints(est.keypoints, est.scores, n, n)
        notes = sk.clamp_inside()
        keypoints = np.column_stack([est.keypoints, est.scores]) if est.scores is not None else None
        ctx = ValidationContext(rgb, mask, sk, n, fj["transform"], keypoints=keypoints)
        vreport = self.validator.validate(ctx)
        sk = apply_report(sk, vreport)
        Image.fromarray(mask, "L").save(d / "mask.png")
        write_json(d / "skeleton.json", sk.to_dict())
        write_json(d / "validation.json", {**vreport.to_dict(), "pose_notes": notes})
        self._write_overlay(d, rgb, sk)
        return self.skeleton_state(sid)

    def _write_overlay(self, d: Path, rgb: np.ndarray, sk: Skeleton) -> None:
        Image.fromarray(bundle_mod.draw_overlay(rgb, sk)).save(d / "overlay.png")

    def _load_skeleton(self, d: Path) -> Skeleton:
        if not (d / "skeleton.json").exists():
            raise NotReadyError("No skeleton yet. Run the detection step first.")
        return Skeleton.from_dict(read_json(d / "skeleton.json"))

    def skeleton_state(self, sid: str) -> dict:
        d = self.store.path(sid)
        sk = self._load_skeleton(d)
        v = read_json(d / "validation.json") if (d / "validation.json").exists() else {}
        return {
            "skeleton": sk.to_dict(),
            "validation": v,
            "blockers": binding_blockers(sk),
            "pose_estimator": self.pose.name,
        }

    # ---- stage 4: correction / confirmation --------------------------------------------------
    def update_skeleton(self, sid: str, moves: dict[str, list[float]], confirm_all: bool) -> dict:
        d = self.store.path(sid)
        sk = self._load_skeleton(d)
        for name, xy in moves.items():
            try:
                sk.joint(name)
            except KeyError:
                raise SkeletonError(f"Unknown joint {name!r}.", code="unknown_joint") from None
            if len(xy) != 2:
                raise SkeletonError("A joint position is [x, y].", code="bad_joint")
            sk.move(name, xy[0], xy[1])
        if confirm_all:
            sk = confirm(sk)
        write_json(d / "skeleton.json", sk.to_dict())
        rgb = np.asarray(Image.open(d / "framed.png").convert("RGB"))
        self._write_overlay(d, rgb, sk)
        for stale in ("animation.json", "animation.gif", *MESH_RESULTS):
            (d / stale).unlink(missing_ok=True)
        return self.skeleton_state(sid)

    # ---- stage 5: bundle + animation --------------------------------------------------------
    def build_bundle(self, sid: str) -> bundle_mod.BundleInfo:
        d = self.store.path(sid)
        sk = self._load_skeleton(d)
        blockers = binding_blockers(sk)
        if blockers:
            raise PipelineError(
                "These joints are marked absent; confirm or move them first: "
                + ", ".join(blockers),
                code="unresolved_joints",
                status=409,
            )
        rgb = np.asarray(Image.open(d / "framed.png").convert("RGB"))
        mask = np.asarray(Image.open(d / "mask.png").convert("L"))
        b = d / "bundle"
        for f in b.glob("*") if b.exists() else []:
            f.unlink()
        info = bundle_mod.write_bundle(b, rgb, mask, sk)
        Image.open(b / "joint_overlay.png").save(d / "texture.png")  # preview for the UI
        return info

    def start_animation(self, sid: str, motion: str) -> dict:
        d = self.store.path(sid)
        st = self.runner.status()
        if not st["available"]:
            raise PipelineError(
                "The animation renderer is not set up: " + "; ".join(st["problems"]),
                code="renderer_unavailable",
                status=503,
            )
        if motion not in st["motions"]:
            raise PipelineError(f"Unknown motion {motion!r}.", code="unknown_motion", status=400)
        info = self.build_bundle(sid)  # raises if joints are unresolved / mask unusable
        write_json(
            d / "animation.json", {"status": "running", "motion": motion, "started": time.time()}
        )
        self._pool.submit(self._render, d, info.directory, motion)
        return self.animation_state(sid)

    def _render(self, d: Path, bundle_dir: Path, motion: str) -> None:
        t0 = time.time()
        try:
            self.runner.render(bundle_dir, motion, d / "animation.gif")
            write_json(d / "animation.json", {"status": "done", "motion": motion,
                                              "seconds": round(time.time() - t0, 1)})  # fmt: skip
        except PipelineError as exc:
            write_json(
                d / "animation.json",
                {"status": "error", "motion": motion, "error": exc.to_detail()},
            )
        except Exception as exc:  # never leave the job "running" forever
            err = {"code": "render_crash", "message": str(exc)[:300]}
            write_json(d / "animation.json", {"status": "error", "motion": motion, "error": err})

    def animation_state(self, sid: str) -> dict:
        d = self.store.path(sid)
        f = d / "animation.json"
        return json.loads(f.read_text()) if f.exists() else {"status": "none"}

    # ---- stage 5: Meta's mesh over the body (no animation) ----------------------------------
    def start_mesh(self, sid: str) -> dict:
        d = self.store.path(sid)
        st = self.mesher.status()
        if not st["available"]:
            raise PipelineError(
                "Meta's mesh builder is not set up: " + "; ".join(st["problems"]),
                code="mesher_unavailable",
                status=503,
            )
        info = self.build_bundle(sid)  # raises if joints are unresolved / mask unusable
        for f in MESH_RESULTS:
            (d / f).unlink(missing_ok=True)
        write_json(d / "mesh_state.json", {"status": "running", "started": time.time()})
        self._pool.submit(self._mesh, d, info)
        return self.mesh_state(sid)

    def _mesh(self, d: Path, info: bundle_mod.BundleInfo) -> None:
        t0 = time.time()
        try:
            mesh = self.mesher.build(info.directory, d / "mesh.json")
            self._write_mesh_images(d, info.directory, mesh)
            write_json(
                d / "mesh_state.json",
                {"status": "done", "seconds": round(time.time() - t0, 1),
                 "crop": list(info.crop), "summary": mesh.summary()},
            )  # fmt: skip
        except PipelineError as exc:
            write_json(d / "mesh_state.json", {"status": "error", "error": exc.to_detail()})
        except Exception as exc:  # never leave the job "running" forever
            err = {"code": "mesh_crash", "message": str(exc)[:300]}
            write_json(d / "mesh_state.json", {"status": "error", "error": err})

    @staticmethod
    def _write_mesh_images(d: Path, bundle_dir: Path, mesh: Mesh) -> None:
        tex = np.asarray(Image.open(bundle_dir / "texture.png").convert("RGB"))
        Image.fromarray(draw_wireframe(tex, mesh)).save(d / "mesh_overlay.png")
        Image.fromarray(draw_binding(tex, mesh)).save(d / "mesh_binding.png")

    def mesh_state(self, sid: str) -> dict:
        f = self.store.path(sid) / "mesh_state.json"
        return json.loads(f.read_text()) if f.exists() else {"status": "none"}

    # ---- files / lifecycle -------------------------------------------------------------------
    def file_path(self, sid: str, name: str) -> Path:
        if name not in FILES:
            raise NotFoundError("Unknown file.")
        p = self.store.path(sid) / name
        if not p.exists():
            raise NotFoundError("That file does not exist yet.")
        return p

    def delete(self, sid: str) -> None:
        self.store.delete(sid)

    def health(self) -> dict:
        return {"pose": self.pose.health(), "renderer": self.runner.status(),
                "mesher": self.mesher.status(), "validator": self.validator.name}  # fmt: skip
