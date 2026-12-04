"""Validate an uploaded or canvas-drawn image and make a working copy.

The original bytes are kept untouched. Everything done to make the working copy is recorded in
``IngestResult.transforms`` so the chain original -> working -> framed is auditable.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from ..segment import MIN_CONTRAST, darkness_map
from .errors import InputError
from .framing import check_thumb
from .settings import Settings

ALLOWED_FORMATS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}


@dataclass
class IngestResult:
    original: bytes
    original_ext: str
    original_size: tuple[int, int]
    working: Image.Image  # RGB, upright, flattened onto white, possibly downscaled
    transforms: list[str] = field(default_factory=list)


def ingest(data: bytes, settings: Settings) -> IngestResult:
    if not data:
        raise InputError("The file is empty.", code="empty")
    if len(data) > settings.max_upload_bytes:
        mb = settings.max_upload_bytes // (1024 * 1024)
        raise InputError(f"Image is larger than {mb} MB.", code="too_large", status=413)
    try:
        img = Image.open(io.BytesIO(data))
        fmt = img.format
        w, h = img.size  # lazy: nothing decoded yet
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise InputError("That file is not an image we can read.", code="unreadable") from exc
    if fmt not in ALLOWED_FORMATS:
        raise InputError(
            f"Unsupported image type ({fmt}). Please use PNG, JPG or WEBP.",
            code="unsupported_format",
            status=415,
        )
    if w * h > settings.max_pixels:
        raise InputError(
            f"Image is too large ({w}x{h} pixels). Please use a smaller photo.",
            code="too_many_pixels",
            status=413,
        )
    if min(w, h) < settings.min_side:
        raise InputError(
            f"Image is too small ({w}x{h}). Use at least {settings.min_side} pixels per side.",
            code="too_small",
        )
    try:
        img.load()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise InputError("That image is damaged and cannot be read.", code="unreadable") from exc

    transforms: list[str] = []
    if img.getexif().get(0x0112, 1) not in (0, 1):  # EXIF orientation tag
        transforms.append("exif_transpose")
        img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P") or "transparency" in img.info:
        rgba = img.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        canvas.alpha_composite(rgba)
        img = canvas.convert("RGB")
        transforms.append("flatten_alpha_on_white")
    else:
        img = img.convert("RGB")
    if max(img.size) > settings.working_max_side:
        s = settings.working_max_side / max(img.size)
        new = (max(1, round(img.width * s)), max(1, round(img.height * s)))
        transforms.append(f"downscale {img.width}x{img.height}->{new[0]}x{new[1]}")
        img = img.resize(new, Image.Resampling.LANCZOS)

    d = darkness_map(check_thumb(np.asarray(img))[0])
    if float(np.percentile(d, 99.7)) < MIN_CONTRAST:
        raise InputError(
            "We could not see a drawing. Try darker lines on plain paper.", code="blank", status=422
        )
    return IngestResult(data, ALLOWED_FORMATS[fmt], (w, h), img, transforms)
