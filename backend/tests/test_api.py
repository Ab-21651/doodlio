import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from doodlio import templates
from doodlio.api import app
from doodlio.synth import Spec, render

client = TestClient(app)


def upload(arr_or_img, name="d.png"):
    img = arr_or_img if isinstance(arr_or_img, Image.Image) else Image.fromarray(arr_or_img)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return client.post("/api/analyze", files={"file": (name, buf.getvalue(), "image/png")})


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


@pytest.mark.parametrize("tid", list(templates.TEMPLATES))
def test_every_template_opens_and_frames_cleanly(tid, client):
    """Templates are real drawings, so the deprecated /api/analyze baseline is not their gate.

    What matters is that the creator accepts them and the default frame needs no fixing.
    """
    png = templates.png(tid)
    assert Image.open(io.BytesIO(png)).size == (512, 512)
    s = client.post("/api/v2/sessions", files={"file": (f"{tid}.png", png, "image/png")}).json()
    r = client.put(f"/api/v2/sessions/{s['id']}/frame", json=s["default_transform"]).json()
    assert r["can_continue"], r["report"]


def test_template_endpoints():
    items = client.get("/api/templates").json()
    assert len(items) == len(templates.TEMPLATES)
    r = client.get(items[0]["url"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert client.get("/api/templates/nope.png").status_code == 404


def test_complete_drawing_is_accepted_with_cutout():
    r = upload(render(Spec("dress", 2, 2, seed=5))).json()
    assert r["accepted"] and r["limbs"] == 4 and r["cutout"].startswith("data:image/png;base64,")


def test_missing_limb_is_discarded_and_templates_offered():
    r = upload(render(Spec("stick", 1, 2, seed=6))).json()
    assert not r["accepted"] and r["verdict"] == "missing_limb"
    assert r["cutout"] is None and len(r["templates"]) >= 3


def test_extra_limb_is_discarded():
    assert upload(render(Spec("boxy", 2, 3, seed=8))).json()["verdict"] == "extra_limb"


def test_non_image_rejected():
    r = client.post("/api/analyze", files={"file": ("x.txt", b"hello", "text/plain")})
    assert r.status_code == 400


def test_oversize_rejected():
    r = client.post(
        "/api/analyze", files={"file": ("x.png", b"0" * (9 * 1024 * 1024), "image/png")}
    )
    assert r.status_code == 413


def test_tip_positions_land_on_the_cutout():
    import numpy as np

    r = upload(render(Spec("stick", 2, 2, seed=14))).json()
    import base64

    cut = Image.open(io.BytesIO(base64.b64decode(r["cutout"].split(",", 1)[1])))
    alpha = np.asarray(cut.convert("RGBA"))[..., 3]
    h, w = alpha.shape
    assert len(r["tips"]) == 4
    for x, y in r["tips"]:
        assert 0 <= x <= 1 and 0 <= y <= 1
        py, px = min(h - 1, int(y * h)), min(w - 1, int(x * w))
        # a limb tip sits on the (filled) character, give or take a few pixels
        assert alpha[max(0, py - 6) : py + 7, max(0, px - 6) : px + 7].max() > 0


def test_web_pages_must_be_revalidated_by_the_browser():
    r = client.get("/index.html")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
