"""Browser tests: the landing page, then the creator flow with a good and a bad drawing."""

import io
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from PIL import Image

from doodlio.api import app
from doodlio.synth import Spec, render

pytestmark = pytest.mark.e2e
playwright = pytest.importorskip("playwright.sync_api")
SHOTS = Path(__file__).resolve().parents[3] / "docs" / "screenshots"


@pytest.fixture(scope="module")
def base_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join(5)


@pytest.fixture(scope="module")
def page(base_url):
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        pg.on("pageerror", lambda e: pytest.fail(f"JS error: {e}"))
        SHOTS.mkdir(parents=True, exist_ok=True)
        yield pg
        b.close()


def png(spec: Spec, tmp_path, name):
    path = tmp_path / name
    Image.fromarray(render(spec)).save(path)
    return str(path)


def test_landing_has_required_copy(page, base_url):
    page.goto(base_url + "/")
    body = page.inner_text("body")
    for s in [
        "Draw a character. Then move it like you.",
        "No drawing skill needed · No rigging · Just a webcam",
        "Meet its skeleton",
        "Coming soon",
        "Ready when your drawing is.",
        "Supervisor: Ahmad Raza",
    ]:
        assert s in body, s
    assert "No generative AI" not in body and "COPPA" not in body
    page.evaluate("document.querySelectorAll('.rev').forEach(e => e.classList.add('in'))")
    page.wait_for_timeout(900)
    page.screenshot(path=str(SHOTS / "landing.png"), full_page=True)
    page.click("nav >> text=Open the creator")
    assert page.url.endswith("/creator.html")


def test_good_drawing_is_accepted(page, base_url, tmp_path):
    page.goto(base_url + "/creator.html")
    page.set_input_files("#file", png(Spec("dress", 2, 2, seed=5), tmp_path, "ok.png"))
    page.click("#check")
    page.wait_for_selector(".verdict.ok")
    assert "4" in page.inner_text("#resText")
    assert page.locator(".preview .dot").count() == 4
    page.wait_for_timeout(1800)
    page.screenshot(path=str(SHOTS / "creator-accepted.png"), full_page=True)


def test_missing_limb_is_discarded_with_templates(page, base_url, tmp_path):
    page.goto(base_url + "/creator.html")
    page.set_input_files("#file", png(Spec("stick", 1, 2, seed=6), tmp_path, "bad.png"))
    page.click("#check")
    page.wait_for_selector(".verdict.bad")
    assert "threw this drawing away" in page.inner_text("#resText")
    page.wait_for_selector("#gal1 img")
    assert page.locator("#gal1 button").count() >= 3
    page.screenshot(path=str(SHOTS / "creator-rejected.png"), full_page=True)
    page.click("#gal1 button >> nth=0")  # a template becomes a drawing guide
    assert page.is_visible("#pad")


def test_drawn_character_is_analysed(page, base_url):
    page.goto(base_url + "/creator.html")
    page.click("text=Draw here")
    box = page.locator("#pad").bounding_box()
    cx, cy, s = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, box["width"]
    m = page.mouse

    def stroke(*pts):
        m.move(cx + pts[0][0] * s, cy + pts[0][1] * s)
        m.down()
        for x, y in pts[1:]:
            m.move(cx + x * s, cy + y * s, steps=6)
        m.up()

    stroke(
        *[
            (
                0.06 * __import__("math").cos(a / 6 * 6.3),
                -0.33 + 0.06 * __import__("math").sin(a / 6 * 6.3),
            )
            for a in range(7)
        ]
    )
    stroke((0, -0.27), (0, 0.05))  # torso
    stroke((-0.2, 0.0), (0, -0.2), (0.2, 0.0))  # arms
    stroke((-0.12, 0.3), (0, 0.05), (0.12, 0.3))  # legs
    page.click("#check")
    page.wait_for_selector("#result:not([hidden]) .verdict")
    page.wait_for_timeout(1800)  # let the dots pop in
    page.screenshot(path=str(SHOTS / "creator-drawn.png"), full_page=True)
    assert page.locator("#resText .verdict").inner_text().strip() != ""
    _ = io
