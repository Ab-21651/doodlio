"""Runtime configuration, read from environment variables (all optional)."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


def _path(name: str) -> Path | None:
    v = os.environ.get(name)
    return Path(v).expanduser() if v else None


@dataclass(frozen=True)
class Settings:
    # where per-session files live (originals, framed image, mask, skeleton, bundle, video)
    data_dir: Path = field(default_factory=lambda: Path(tempfile.gettempdir()) / "doodlio-sessions")
    session_ttl_s: int = 3600  # sessions older than this are purged

    # input limits
    max_upload_bytes: int = 8 * 1024 * 1024
    max_pixels: int = 40_000_000  # reject decompression bombs / absurd images
    min_side: int = 64
    working_max_side: int = 3000  # working copy is downscaled to at most this

    # framing: the square box the child fits the drawing into. This is exactly what the pose
    # model sees (Meta resizes its input to <= 1000 px as well).
    frame_size: int = 1000

    # Meta pose estimator served by TorchServe (local only unless explicitly allowed)
    torchserve_url: str = "http://127.0.0.1:8080"
    torchserve_management_url: str = "http://127.0.0.1:8081"
    pose_model: str = "drawn_humanoid_pose_estimator"
    pose_timeout_s: float = 60.0
    allow_remote_pose: bool = False

    # Limb check: "" = the model bundled in backend/doodlio/assets, "off" = no check, else a path
    limb_model: str = ""

    # Meta AnimatedDrawings renderer: separate checkout + separate Python env (Meta's pins
    # conflict with Doodlio's), driven through a subprocess worker.
    ad_root: Path | None = None
    ad_python: Path | None = None
    render_timeout_s: float = 300.0

    @classmethod
    def from_env(cls) -> Settings:
        kw: dict = {}
        if (p := _path("DOODLIO_DATA_DIR")) is not None:
            kw["data_dir"] = p
        for env, attr, cast in [
            ("DOODLIO_SESSION_TTL_S", "session_ttl_s", int),
            ("DOODLIO_FRAME_SIZE", "frame_size", int),
            ("DOODLIO_TORCHSERVE_URL", "torchserve_url", str),
            ("DOODLIO_TORCHSERVE_MGMT_URL", "torchserve_management_url", str),
            ("DOODLIO_POSE_MODEL", "pose_model", str),
            ("DOODLIO_POSE_TIMEOUT_S", "pose_timeout_s", float),
            ("DOODLIO_LIMB_MODEL", "limb_model", str),
            ("DOODLIO_RENDER_TIMEOUT_S", "render_timeout_s", float),
        ]:
            if env in os.environ:
                kw[attr] = cast(os.environ[env])
        if os.environ.get("DOODLIO_ALLOW_REMOTE_POSE") == "1":
            kw["allow_remote_pose"] = True
        kw["ad_root"] = _path("DOODLIO_AD_ROOT")
        kw["ad_python"] = _path("DOODLIO_AD_PYTHON")
        return cls(**kw)
