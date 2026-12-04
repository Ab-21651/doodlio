"""Subprocess entry point, run with the *AnimatedDrawings* Python (not Doodlio's).

Builds Meta's ``AnimatedDrawing`` for a character bundle and dumps what its constructor made: the
2D mesh (outline + interior points, Delaunay, triangles outside the outline dropped) and the
triangle -> bone binding (each triangle is bound to the bone whose seeds reach its centroid first
through the mask). Nothing is posed, retargeted or rendered, and no OpenGL context is created.

Usage: python -I mesh_worker.py '<json>' with the absolute paths ``char_cfg``, ``motion_cfg``,
``retarget_cfg`` and ``out`` (a JSON file). Vertices are written in **bundle pixels**
(x right, y down), the same space as ``texture.png`` and the joints in ``char_cfg.yaml``.

Meta stores the character rotated: ``np.rot90(img, 3)`` padded to an ``img_dim`` square, vertices
divided by ``img_dim``. So ``x = v0 * dim`` and ``y = (height - 1) - v1 * dim``.
"""

import json
import sys
from pathlib import Path

import numpy as np
import yaml


def main() -> None:
    a = json.loads(sys.argv[1])
    # read the joints before Meta's constructor: it mutates the loaded config in place
    raw = yaml.safe_load(Path(a["char_cfg"]).read_text())
    from animated_drawings.config import (  # noqa: PLC0415 (import after env is set up)
        CharacterConfig,
        MotionConfig,
        RetargetConfig,
    )
    from animated_drawings.model.animated_drawing import AnimatedDrawing  # noqa: PLC0415

    ad = AnimatedDrawing(
        CharacterConfig(a["char_cfg"]),
        RetargetConfig(a["retarget_cfg"]),
        MotionConfig(a["motion_cfg"]),
    )
    dim, height, width = ad.img_dim, int(raw["height"]), int(raw["width"])
    verts = np.asarray(ad.mesh["vertices"], dtype=float)
    px = np.stack([verts[:, 0] * dim, (height - 1) - verts[:, 1] * dim], axis=1)

    # Meta's per-bone triangle lists are flat vertex-index arrays, three per triangle
    triangles, bone = [], []
    for name, flat in ad.joint_to_tri_v_idx.items():
        for tri in np.asarray(flat).reshape(-1, 3):
            triangles.append([int(i) for i in tri])
            bone.append(name)

    # Triangles whose centroid sits in a mask island no bone seed touches are never reached by
    # Meta's search; its lookup then falls back to index -1, i.e. the LAST joint. Detect them.
    from skimage import measure  # noqa: PLC0415

    labels = measure.label(ad.mask > 0, connectivity=2)
    seeds = set()
    joints = {j["name"]: j for j in raw["skeleton"]}
    for j in raw["skeleton"]:
        if j["parent"] is None:
            continue
        p = joints[j["parent"]]["loc"]
        for t in np.linspace(0, 1, 20, endpoint=False):
            sx = round(j["loc"][0] + (p[0] - j["loc"][0]) * t)
            sy = round(j["loc"][1] + (p[1] - j["loc"][1]) * t)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    x, y = sx + dx, (height - 1) - (sy + dy)  # into Meta's rotated frame
                    if 0 <= x < dim and 0 <= y < dim and labels[x, y]:
                        seeds.add(int(labels[x, y]))
    unbound = []
    for k, tri in enumerate(triangles):
        c = (verts[tri].mean(axis=0) * dim).round().astype(int)
        lab = labels[c[0], c[1]] if 0 <= c[0] < dim and 0 <= c[1] < dim else 0
        if lab == 0 or int(lab) not in seeds:
            unbound.append(k)

    out = {
        "size": [width, height],
        "vertices": [[round(float(x), 2), round(float(y), 2)] for x, y in px],
        "triangles": triangles,
        "bone": bone,  # bone (= the child joint of the bone) each triangle is bound to
        "unbound": unbound,  # triangles no bone reaches (Meta binds those to the last joint)
        "joints": [
            {"name": j["name"], "parent": j["parent"], "x": j["loc"][0], "y": j["loc"][1]}
            for j in raw["skeleton"]
        ],
        "mask_islands": int(labels.max()),
        "meta_commit_note": "mesh and binding come from animated_drawing.AnimatedDrawing",
    }
    Path(a["out"]).write_text(json.dumps(out))


if __name__ == "__main__":
    main()
