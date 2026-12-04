"""Starter characters: simple children's drawings to trace or use as they are.

The pictures come from Meta's Amateur Drawings Dataset (CC BY-NC 4.0, non-commercial research
use, attribution required). Each one was cropped to its figure, the paper was turned white and the
image saved as a small 512 x 512 PNG in ``assets/templates``.
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image

ASSETS = Path(__file__).resolve().parent / "assets" / "templates"

# id -> display name; the id is the file name in assets/templates
TEMPLATES = {
    "pip": "Pip",
    "spike": "Spike",
    "bluey": "Grin",
    "dancy": "Dancy",
    "robo": "Robo",
    "smiley": "Sunny",
}

ATTRIBUTION = "Drawings from Meta's Amateur Drawings Dataset (CC BY-NC 4.0)."


def listing() -> list[dict]:
    return [{"id": k, "name": n, "url": f"/api/templates/{k}.png"} for k, n in TEMPLATES.items()]


def png(template_id: str, size: int = 512) -> bytes:
    path = ASSETS / f"{template_id}.png"
    if size == 512:
        return path.read_bytes()
    buf = io.BytesIO()
    Image.open(path).convert("RGB").resize((size, size), Image.LANCZOS).save(buf, "PNG")
    return buf.getvalue()
