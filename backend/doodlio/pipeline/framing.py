"""Manual framing: the child moves and resizes the drawing inside a square frame.

This replaces Meta's automatic *detector* (bounding-box finding). It is NOT a segmentation: the
framed image still contains paper, so the character mask comes from ``meta_segment`` afterwards.

The whole transform is one similarity map from working-image pixels to frame pixels::

    x_frame = x_work * scale + tx        y_frame = y_work * scale + ty

and is persisted with the session so the framed image can always be reproduced.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

import numpy as np
from PIL import Image

from ..segment import segment
from .errors import FrameError, SegmentationError
from .meta_segment import mask_looks_like_background
from .meta_segment import segment as meta_segment

MIN_SCALE_FACTOR = 0.05  # relative to the "fit" scale
MAX_SCALE_FACTOR = 8.0
EDGE_PX = 2  # ink within this many px of the frame edge counts as touching it
CHECK_SIDE = 400  # longest side used for the cheap ink checks
SMALL_FRACTION = 0.25  # character's longest side below this share of the frame -> warn


@dataclass(frozen=True)
class FrameTransform:
    scale: float
    tx: float
    ty: float

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class FrameReport:
    empty: bool
    bbox: tuple[int, int, int, int] | None  # ink bbox in frame pixels (x0, y0, x1, y1)
    touches: list[str] = field(default_factory=list)  # 'left' | 'right' | 'top' | 'bottom'
    warnings: list[str] = field(
        default_factory=list
    )  # cut_off | too_small | multiple_drawings | background_in_frame

    def to_dict(self) -> dict:
        return asdict(self)


def fit_scale(work_size: tuple[int, int], frame: int, margin: float = 0.06) -> float:
    """Scale at which the whole working image fits inside the frame with a small margin."""
    w, h = work_size
    return frame * (1 - 2 * margin) / max(w, h)


def default_transform(work_size: tuple[int, int], frame: int) -> FrameTransform:
    """The 'Reset' state: the whole image, centred, fully visible."""
    s = fit_scale(work_size, frame)
    w, h = work_size
    return FrameTransform(s, (frame - w * s) / 2, (frame - h * s) / 2)


def validate_transform(t: FrameTransform, work_size: tuple[int, int], frame: int) -> None:
    if not all(math.isfinite(v) for v in (t.scale, t.tx, t.ty)):
        raise FrameError("Frame values must be numbers.", code="bad_frame_values")
    base = fit_scale(work_size, frame)
    if not (base * MIN_SCALE_FACTOR <= t.scale <= base * MAX_SCALE_FACTOR):
        raise FrameError("The drawing is zoomed too far in or out.", code="bad_scale")
    w, h = work_size
    x0, y0, x1, y1 = t.tx, t.ty, t.tx + w * t.scale, t.ty + h * t.scale
    if x1 <= 0 or y1 <= 0 or x0 >= frame or y0 >= frame:
        raise FrameError("The drawing is outside the frame.", code="outside_frame")


def render_frame(work: Image.Image, t: FrameTransform, frame: int) -> Image.Image:
    """Render the working image through ``t`` onto a white ``frame`` x ``frame`` canvas."""
    validate_transform(t, work.size, frame)
    w, h = work.size
    canvas = Image.new("RGB", (frame, frame), (255, 255, 255))
    # visible part of the source, in source pixels
    sx0, sy0 = max(0.0, -t.tx / t.scale), max(0.0, -t.ty / t.scale)
    sx1, sy1 = min(float(w), (frame - t.tx) / t.scale), min(float(h), (frame - t.ty) / t.scale)
    if sx1 <= sx0 or sy1 <= sy0:
        return canvas
    dx0, dy0 = round(sx0 * t.scale + t.tx), round(sy0 * t.scale + t.ty)
    dx1, dy1 = round(sx1 * t.scale + t.tx), round(sy1 * t.scale + t.ty)
    dw, dh = max(1, dx1 - dx0), max(1, dy1 - dy0)
    part = work.resize((dw, dh), Image.Resampling.LANCZOS, box=(sx0, sy0, sx1, sy1))
    canvas.paste(part, (dx0, dy0))
    return canvas


def check_thumb(rgb: np.ndarray, max_side: int = CHECK_SIDE) -> tuple[np.ndarray, int]:
    """Shrink for the cheap "is there ink / where" checks, returning (thumbnail, factor).

    Uses block-minimum pooling (ink is dark) so thin pen lines survive the shrink at full
    contrast, unlike averaging. The classical darkness map is a large-kernel dilation and takes
    seconds at 1000 px, which is too slow for a live preview.
    """
    f = max(1, math.ceil(max(rgb.shape[:2]) / max_side))
    if f == 1:
        return rgb, 1
    h, w = (rgb.shape[0] // f) * f, (rgb.shape[1] // f) * f
    blocks = rgb[:h, :w].reshape(h // f, f, w // f, f, rgb.shape[2])
    return blocks.min(axis=(1, 3)), f


def inspect_frame(framed: Image.Image) -> FrameReport:
    """Say whether the frame has a drawing, and whether it looks cut off or too small.

    Runs on a thumbnail (see ``check_thumb``); bounding boxes are scaled back and are accurate to
    about one thumbnail block. This is only a UI hint: the real mask comes from ``meta_segment``.
    """
    full = np.asarray(framed.convert("RGB"))
    rgb, f = check_thumb(full)
    seg = segment(rgb)
    if not seg.found:
        return FrameReport(empty=True, bbox=None)
    tx0, ty0, tx1, ty1 = seg.bbox
    x0, y0, x1, y1 = tx0 * f, ty0 * f, tx1 * f, ty1 * f
    n = full.shape[0]
    edge = EDGE_PX + f - 1
    touches = [
        side
        for side, hit in (
            ("left", x0 <= edge),
            ("right", x1 >= n - edge),
            ("top", y0 <= edge),
            ("bottom", y1 >= n - edge),
        )
        if hit
    ]
    warnings = []
    if touches:
        warnings.append("cut_off")
    if max(x1 - x0, y1 - y0) < SMALL_FRACTION * n:
        warnings.append("too_small")
    if seg.other_characters:
        warnings.append("multiple_drawings")
    try:  # the mask Meta's pipeline will really use; ~0.1 s at 1000 px
        if mask_looks_like_background(meta_segment(full)):
            warnings.append("background_in_frame")
    except SegmentationError:
        pass
    return FrameReport(False, (x0, y0, x1, y1), touches, warnings)
