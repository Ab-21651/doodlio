"""Run Meta's mesh/rig/retarget/render on a character bundle.

Meta's package pins old numpy/scipy/shapely that cannot share an environment with Doodlio, so the
renderer runs as a **subprocess in its own Python env** (``DOODLIO_AD_PYTHON``) against a checkout
of AnimatedDrawings (``DOODLIO_AD_ROOT``). The worker uses Meta's headless Mesa view (needs
``libosmesa6``); no window or GPU is required.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .errors import PipelineError
from .settings import Settings

WORKER = Path(__file__).with_name("render_worker.py")
# Each motion's BVH comes from a different skeleton family, and Meta pairs it with the retarget
# config for that family (a mismatch fails with "'RightArm' is not in list"). Default: the "fair1"
# family used by dab, jumping, wave_hello and zombie.
DEFAULT_RETARGET = "fair1_ppf"
RETARGET_FOR_MOTION = {"jumping_jacks": "cmu1_pfp", "jesse_dance": "mixamo_fff"}


def retarget_for(motion: str) -> str:
    return RETARGET_FOR_MOTION.get(motion, DEFAULT_RETARGET)


def worker_env() -> dict[str, str]:
    """Minimal environment for the Meta subprocess. Windows also needs its system variables, or
    Python there cannot start (SYSTEMROOT) or find a temp dir."""
    keys = ("PATH", "HOME", "SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP", "USERPROFILE")
    env = {k: os.environ[k] for k in keys if k in os.environ}
    return {**env, "TQDM_DISABLE": "1", "PYTHONNOUSERSITE": "1"}


class RendererUnavailable(PipelineError):
    code = "renderer_unavailable"
    status = 503


class RenderFailed(PipelineError):
    code = "render_failed"
    status = 500


@dataclass(frozen=True)
class RenderRunner:
    settings: Settings

    def _root(self) -> Path | None:
        return self.settings.ad_root

    def motions(self) -> list[str]:
        root = self._root()
        d = root / "examples" / "config" / "motion" if root else None
        return sorted(p.stem for p in d.glob("*.yaml")) if d and d.is_dir() else []

    def status(self) -> dict:
        s = self.settings
        problems = []
        if not s.ad_root or not (s.ad_root / "animated_drawings").is_dir():
            problems.append("DOODLIO_AD_ROOT does not point at an AnimatedDrawings checkout")
        if not s.ad_python or not Path(s.ad_python).exists():
            problems.append("DOODLIO_AD_PYTHON does not point at the AnimatedDrawings Python env")
        return {"available": not problems, "problems": problems, "motions": self.motions()}

    def render(self, bundle_dir: Path, motion: str, out_gif: Path) -> Path:
        st = self.status()
        if not st["available"]:
            raise RendererUnavailable(
                "The animation renderer is not set up: " + "; ".join(st["problems"])
            )
        if motion not in st["motions"]:
            raise RenderFailed(f"Unknown motion {motion!r}.", code="unknown_motion", status=400)
        root = self.settings.ad_root
        assert root is not None
        args = {
            "char_cfg": str(Path(bundle_dir, "char_cfg.yaml").resolve()),
            "motion_cfg": str(root / "examples" / "config" / "motion" / f"{motion}.yaml"),
            "retarget_cfg": str(
                root / "examples" / "config" / "retarget" / f"{retarget_for(motion)}.yaml"
            ),
            "out": str(out_gif.resolve()),
        }
        env = worker_env()
        try:
            p = subprocess.run(  # noqa: S603
                [str(self.settings.ad_python), "-I", str(WORKER), json.dumps(args)],
                capture_output=True,
                text=True,
                timeout=self.settings.render_timeout_s,
                env=env,
                cwd=str(bundle_dir),
            )
        except subprocess.TimeoutExpired as exc:
            raise RenderFailed(
                "Rendering took too long and was stopped.", code="render_timeout"
            ) from exc
        if p.returncode != 0 or not out_gif.exists():
            tail = (p.stderr or p.stdout)[-600:]
            raise RenderFailed(f"Meta's renderer failed: {tail}")
        return out_gif
