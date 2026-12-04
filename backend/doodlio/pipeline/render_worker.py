"""Subprocess entry point, run with the *AnimatedDrawings* Python (not Doodlio's).

Usage: python -I render_worker.py '<json>' where the JSON has the absolute paths
``char_cfg``, ``motion_cfg``, ``retarget_cfg`` and ``out``.
Imports only the standard library and ``animated_drawings``/``yaml``.
"""

import json
import sys
from pathlib import Path

import yaml


def main() -> None:
    a = json.loads(sys.argv[1])
    out = Path(a["out"])
    mvc = {
        "scene": {
            "ANIMATED_CHARACTERS": [
                {
                    "character_cfg": a["char_cfg"],
                    "motion_cfg": a["motion_cfg"],
                    "retarget_cfg": a["retarget_cfg"],
                }
            ]
        },
        "view": {"USE_MESA": True},  # headless: Mesa software GL, no window needed
        "controller": {"MODE": "video_render", "OUTPUT_VIDEO_PATH": str(out)},
    }
    cfg_path = out.with_suffix(".mvc.yaml")
    cfg_path.write_text(yaml.safe_dump(mvc))
    from animated_drawings import render  # noqa: PLC0415 (import after env is set up)

    render.start(str(cfg_path))


if __name__ == "__main__":
    main()
