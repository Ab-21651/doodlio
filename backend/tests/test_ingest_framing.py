"""Phase 2: input validation, framing transform, preview, reset."""

import io

import numpy as np
import pytest
from PIL import Image

from doodlio.pipeline import framing
from doodlio.pipeline.errors import FrameError, InputError
from doodlio.pipeline.ingest import ingest
from doodlio.pipeline.settings import Settings
from tests.conftest import drawing_png


def png_of(img: Image.Image, fmt="PNG") -> bytes:
    b = io.BytesIO()
    img.save(b, fmt)
    return b.getvalue()


# ---- ingest -------------------------------------------------------------------------------


def test_valid_png_is_accepted_and_original_is_untouched():
    data = drawing_png()
    r = ingest(data, Settings())
    assert r.original == data and r.original_ext == "png"
    assert r.working.mode == "RGB" and r.working.size == r.original_size


def test_jpeg_and_webp_are_accepted():
    img = Image.open(io.BytesIO(drawing_png())).convert("RGB")
    assert ingest(png_of(img, "JPEG"), Settings()).original_ext == "jpg"
    assert ingest(png_of(img, "WEBP"), Settings()).original_ext == "webp"


def test_empty_bytes_rejected():
    with pytest.raises(InputError) as e:
        ingest(b"", Settings())
    assert e.value.code == "empty"


def test_not_an_image_rejected():
    with pytest.raises(InputError) as e:
        ingest(b"hello world", Settings())
    assert e.value.code == "unreadable"


def test_unsupported_format_rejected():
    img = Image.new("RGB", (200, 200), "white")
    with pytest.raises(InputError) as e:
        ingest(png_of(img, "GIF"), Settings())
    assert e.value.code == "unsupported_format" and e.value.status == 415


def test_oversize_file_rejected():
    with pytest.raises(InputError) as e:
        ingest(b"0" * (Settings().max_upload_bytes + 1), Settings())
    assert e.value.code == "too_large" and e.value.status == 413


def test_too_many_pixels_rejected():
    s = Settings(max_pixels=10_000)
    with pytest.raises(InputError) as e:
        ingest(drawing_png(size=400), s)
    assert e.value.code == "too_many_pixels"


def test_tiny_image_rejected():
    with pytest.raises(InputError) as e:
        ingest(png_of(Image.new("RGB", (20, 20), "white")), Settings())
    assert e.value.code == "too_small"


def test_blank_page_rejected():
    with pytest.raises(InputError) as e:
        ingest(png_of(Image.new("RGB", (300, 300), "white")), Settings())
    assert e.value.code == "blank"


def test_transparent_png_is_flattened_on_white_and_recorded():
    rgba = Image.open(io.BytesIO(drawing_png())).convert("RGBA")
    arr = np.asarray(rgba).copy()
    paper = arr[0, 0, :3].astype(int)
    near_paper = np.abs(arr[..., :3].astype(int) - paper).sum(axis=2) < 30
    arr[..., 3] = np.where(near_paper, 0, 255)  # paper becomes transparent
    r = ingest(png_of(Image.fromarray(arr, "RGBA")), Settings())
    assert "flatten_alpha_on_white" in r.transforms
    assert np.asarray(r.working)[0, 0].tolist() == [255, 255, 255]


def test_large_photo_is_downscaled_and_recorded():
    r = ingest(drawing_png(size=900), Settings(working_max_side=500))
    assert max(r.working.size) == 500 and any(t.startswith("downscale") for t in r.transforms)


def test_exif_orientation_is_applied_and_recorded():
    img = Image.open(io.BytesIO(drawing_png())).convert("RGB").crop((0, 0, 500, 300))
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 CW when displayed
    b = io.BytesIO()
    img.save(b, "JPEG", exif=exif)
    r = ingest(b.getvalue(), Settings())
    assert r.working.size == (300, 500) and "exif_transpose" in r.transforms


# ---- framing ------------------------------------------------------------------------------

F = 1000


def test_default_transform_fits_whole_image_centered():
    t = framing.default_transform((800, 400), F)
    assert t.scale == pytest.approx(F * 0.88 / 800)
    assert t.tx == pytest.approx((F - 800 * t.scale) / 2)
    assert t.ty == pytest.approx((F - 400 * t.scale) / 2)


def test_render_frame_is_square_and_shows_the_drawing():
    work = Image.open(io.BytesIO(drawing_png())).convert("RGB")
    t0 = framing.default_transform(work.size, F)
    sc = t0.scale * 1.3  # paper edge outside the frame, whole figure inside (see conftest)
    t = framing.FrameTransform(sc, F / 2 - work.width / 2 * sc, F / 2 - work.height / 2 * sc)
    framed = framing.render_frame(work, t, F)
    assert framed.size == (F, F)
    rep = framing.inspect_frame(framed)
    assert not rep.empty and rep.warnings == []


def test_move_and_resize_change_the_frame():
    work = Image.open(io.BytesIO(drawing_png())).convert("RGB")
    t = framing.default_transform(work.size, F)
    a = np.asarray(framing.render_frame(work, t, F)).astype(int)
    moved = framing.FrameTransform(t.scale, t.tx + 120, t.ty)
    b = np.asarray(framing.render_frame(work, moved, F)).astype(int)
    assert np.abs(a - b).mean() > 1
    # moving by 120 px: a column of ink at x moves to x+120
    ia, ib = np.nonzero(a.min(axis=2) < 128)[1], np.nonzero(b.min(axis=2) < 128)[1]
    assert abs((ib.mean() - ia.mean()) - 120) < 3
    big = framing.FrameTransform(t.scale * 1.5, t.tx - 100, t.ty - 100)
    c = framing.render_frame(work, big, F)
    assert (
        framing.inspect_frame(c).bbox
        != framing.inspect_frame(framing.render_frame(work, t, F)).bbox
    )


def test_cut_off_character_is_flagged():
    work = Image.open(io.BytesIO(drawing_png())).convert("RGB")
    t = framing.default_transform(work.size, F)
    zoomed = framing.FrameTransform(t.scale * 2.5, t.tx - 600, t.ty - 600)
    rep = framing.inspect_frame(framing.render_frame(work, zoomed, F))
    assert "cut_off" in rep.warnings and rep.touches


def test_tiny_character_is_flagged():
    work = Image.open(io.BytesIO(drawing_png())).convert("RGB")
    t = framing.default_transform(work.size, F)
    small = framing.FrameTransform(t.scale * 0.2, F * 0.4, F * 0.4)
    assert "too_small" in framing.inspect_frame(framing.render_frame(work, small, F)).warnings


def test_blank_region_of_a_photo_is_an_empty_frame():
    work = Image.open(io.BytesIO(drawing_png())).convert("RGB")
    t = framing.default_transform(work.size, F)
    # shove the drawing almost out of the frame so only blank paper remains
    far = framing.FrameTransform(t.scale, F - 3, F - 3)
    framed = framing.render_frame(work, far, F)
    assert framing.inspect_frame(framed).empty


@pytest.mark.parametrize(
    "t",
    [
        framing.FrameTransform(0.0001, 0, 0),
        framing.FrameTransform(100.0, 0, 0),
        framing.FrameTransform(float("nan"), 0, 0),
        framing.FrameTransform(1.0, 5000, 0),
    ],
)
def test_invalid_transforms_rejected(t):
    with pytest.raises(FrameError):
        framing.validate_transform(t, (700, 700), F)
