"""Starter characters offered when a drawing is rejected."""

from __future__ import annotations

import io

import cv2
from PIL import Image

from .synth import Spec, render

TEMPLATES = {
    "stickster": ("Stickster", Spec("stick", 2, 2, hands=True, seed=101)),
    "dressy": ("Dressy", Spec("dress", 2, 2, seed=202)),
    "boxo": ("Boxo", Spec("boxy", 2, 2, seed=303)),
    "roundy": ("Roundy", Spec("round", 2, 2, seed=404)),
}


def listing() -> list[dict]:
    return [
        {"id": k, "name": n, "url": f"/api/templates/{k}.png"} for k, (n, _) in TEMPLATES.items()
    ]


def png(template_id: str, size: int = 512) -> bytes:
    spec = TEMPLATES[template_id][1]
    img = Image.fromarray(render(spec, 512))
    if size != 512:
        img = Image.fromarray(
            cv2.resize(render(spec, 512), (size, size), interpolation=cv2.INTER_AREA)
        )
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
