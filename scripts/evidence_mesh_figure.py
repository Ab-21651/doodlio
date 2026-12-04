"""Evidence figure for the mesh stage.

Shows the framed drawing, Meta's mesh and the bone binding side by side.

Usage: python evidence_mesh_figure.py SESSION_DIR OUT.jpg
SESSION_DIR is a finished Doodlio session folder
(framed.png, mesh_overlay.png, mesh_binding.png, mesh_state.json).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

PANEL = 420
CAP = 46


def panel(img, text):
    img = cv2.resize(img, (PANEL, PANEL), interpolation=cv2.INTER_AREA)
    bar = np.full((CAP, PANEL, 3), 250, np.uint8)
    cv2.putText(bar, text, (8, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (40, 40, 40), 1, cv2.LINE_AA)
    return np.vstack([img, bar])


def load(path):
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit(f"cannot read {path}")
    h, w = img.shape[:2]
    s = max(h, w)
    out = np.full((s, s, 3), 255, np.uint8)
    out[(s - h) // 2 : (s - h) // 2 + h, (s - w) // 2 : (s - w) // 2 + w] = img
    return out


def main(session: Path, out: Path) -> None:
    st = json.loads((session / "mesh_state.json").read_text())["summary"]
    bones = len(st["triangles_per_bone"])
    notes = (
        f"mesh: {st['vertices']} vertices, {st['triangles']} triangles",
        f"binding: {bones} bones, all with triangles, {st['unbound_triangles']} unbound",
    )
    row = np.hstack(
        [
            panel(load(session / "framed.png"), "framed drawing"),
            panel(load(session / "mesh_overlay.png"), notes[0]),
            panel(load(session / "mesh_binding.png"), notes[1]),
        ]
    )
    cv2.imwrite(str(out), row, [cv2.IMWRITE_JPEG_QUALITY, 88])


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
