import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from doodlio import templates
from doodlio.api import app
from doodlio.limbcheck import analyze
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
def test_every_template_passes_the_classifier(tid):
    assert analyze(Image.open(io.BytesIO(templates.png(tid)))).verdict == "ok"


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
