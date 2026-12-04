"""Browser tests: the landing page, then the creator flow with a good and a bad drawing."""

import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from PIL import Image

from doodlio.api import app
from doodlio.api_v2 import get_service
from doodlio.pipeline.pose_ink_validator import PoseInkValidator
from doodlio.pipeline.service import PipelineService
from doodlio.pipeline.settings import Settings
from doodlio.synth import Spec, render
from tests.conftest import FakePoseEstimator, StubMesher
from tests.test_pose_ink_validator import model as always_flag_model

pytestmark = pytest.mark.e2e
playwright = pytest.importorskip("playwright.sync_api")
SHOTS = Path(__file__).resolve().parents[3] / "docs" / "screenshots"


class StubRenderer:
    """TEST DOUBLE for the Meta renderer: writes a tiny GIF. The real one is covered by
    ``test_render_meta.py`` (marker meta_render)."""

    def status(self):
        return {"available": True, "problems": [], "motions": ["dab", "wave_hello"]}

    def motions(self):
        return ["dab", "wave_hello"]

    def render(self, bundle_dir, motion, out_gif):
        frames = [Image.new("RGB", (64, 64), c) for c in ("white", "pink")]
        frames[0].save(out_gif, save_all=True, append_images=frames[1:], duration=100, loop=0)
        return out_gif


@pytest.fixture(scope="module")
def base_url(tmp_path_factory):
    # FAKE pose estimator + stub renderer: the browser flow is what is under test here
    svc = PipelineService(
        Settings(data_dir=tmp_path_factory.mktemp("sessions")), FakePoseEstimator()
    )
    svc.runner = StubRenderer()
    svc.mesher = StubMesher()
    app.dependency_overrides[get_service] = lambda: svc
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
    app.dependency_overrides.clear()


@pytest.fixture(scope="module")
def page(base_url):
    with playwright.sync_playwright() as p:
        # a pinned Playwright may want a newer Chromium than the machine has: DOODLIO_CHROMIUM
        exe = os.environ.get("DOODLIO_CHROMIUM")
        b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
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
        "Your drawings can move.",
        "Bring My Drawing to Life",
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
    page.click("text=Bring My Drawing to Life")
    page.wait_for_url("**/creator.html")  # the page-flip wipe delays the navigation by a moment


def tx(page):
    return page.evaluate("getComputedStyle(document.querySelector('#fimg')).transform")


def to_frame(page, path):
    page.goto(page.url.split("/creator")[0] + "/creator.html")
    page.set_input_files("#file", path)
    page.click("#check")
    page.wait_for_selector("#frame:not([hidden])")
    page.wait_for_function("document.querySelector('#fimg').complete")


def zoom_in_to_character(page):
    """Wheel-zoom about the centre until the paper edge leaves the square."""
    box = page.locator("#fv").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, -175)  # factor exp(0.0015 * 175) = 1.3
    page.wait_for_function("!document.querySelector('#fcontinue').disabled", timeout=15000)


def test_invalid_file_is_refused_in_the_browser(page, base_url, tmp_path):
    page.goto(base_url + "/creator.html")
    bad = tmp_path / "notes.txt"
    bad.write_text("hello")
    page.set_input_files("#file", str(bad))
    assert "PNG, JPG or WebP" in page.inner_text("#status")
    assert page.is_disabled("#check")


def test_frame_step_move_resize_reset_and_warning(page, base_url, tmp_path):
    page.goto(base_url + "/creator.html")
    to_frame(page, png(Spec("dress", 2, 2, seed=5), tmp_path, "ok.png"))
    # whole sheet inside the square: the paper edge would become the "character"
    page.wait_for_function("document.querySelector('#fwarn').textContent.includes('paper')")
    assert page.is_disabled("#fcontinue")
    start = tx(page)
    zoom_in_to_character(page)  # resize
    assert tx(page) != start and page.inner_text("#fwarn") == ""
    box = page.locator("#fv").bounding_box()  # move: drag
    before = tx(page)
    page.mouse.move(box["x"] + 200, box["y"] + 200)
    page.mouse.down()
    page.mouse.move(box["x"] + 230, box["y"] + 210, steps=4)
    page.mouse.up()
    assert tx(page) != before
    page.click("#freset")  # reset: back to the start and blocked again
    assert tx(page) == start
    page.wait_for_function("document.querySelector('#fwarn').textContent.includes('paper')")
    assert page.is_disabled("#fcontinue")
    page.screenshot(path=str(SHOTS / "creator-frame.png"), full_page=True)


def test_full_flow_upload_frame_skeleton_correct_mesh(page, base_url, tmp_path):
    page.goto(base_url + "/creator.html")
    to_frame(page, png(Spec("dress", 2, 2, seed=5), tmp_path, "ok.png"))
    zoom_in_to_character(page)
    page.click("#fcontinue")
    page.wait_for_selector("#skeleton:not([hidden])")
    assert page.locator("#sksvg .jt").count() == 16
    assert page.locator("#sksvg .bone").count() == 15
    assert "fake-test-double" in page.inner_text("#skinfo")  # the UI says where joints came from
    j = page.locator('.jt[data-joint="left_hand"]')
    b = j.bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    page.mouse.down()
    page.mouse.move(b["x"] + 60, b["y"] - 40, steps=5)
    page.mouse.up()
    page.wait_for_selector('.jt.user_confirmed[data-joint="left_hand"]')  # a drag is a confirmation
    page.click("#skok")
    page.wait_for_selector("#mesh:not([hidden])")
    assert page.is_disabled("#vwire")  # nothing to show before the mesh is built
    page.click("#mego")
    try:
        page.wait_for_selector("#meshprev img", timeout=15000)
    except Exception:
        pytest.fail(f"no mesh shown; status text: {page.inner_text('#mestatus')!r}")
    assert "Done" in page.inner_text("#mestatus") and "triangles" in page.inner_text("#meshinfo")
    page.click("#vbind")
    page.wait_for_function("document.querySelector('#meshprev img').src.includes('mesh_binding')")
    page.screenshot(path=str(SHOTS / "creator-mesh.png"), full_page=True)
    page.click("#startover")
    page.wait_for_selector("#choose:not([hidden])")
    assert page.is_disabled("#check")  # the old drawing is gone


def test_review_prompt_appears_names_no_reason_and_never_blocks(page, base_url, tmp_path):
    svc = app.dependency_overrides[get_service]()
    original, svc.validator = svc.validator, PoseInkValidator(always_flag_model(0.9, 0.9))
    try:
        page.goto(base_url + "/creator.html")
        to_frame(page, png(Spec("dress", 2, 2, seed=5), tmp_path, "ok.png"))
        zoom_in_to_character(page)
        page.click("#fcontinue")
        page.wait_for_selector("#skeleton:not([hidden])")
        assert page.is_visible("#skreview")
        text = page.inner_text("#skreview")
        assert "Take another look" in text and "head, two arms and two legs" in text
        assert not any(w in text.lower() for w in ("missing", "extra", "wrong", "error"))
        # the how-to-draw clip sits in the card, with the parts a person needs
        assert page.get_attribute("#howvid", "src") == "media/how-to-draw.mp4"
        assert page.locator("#howparts li").count() == 6
        assert "Redraw with help" in page.inner_text("#skretry")
        page.screenshot(path=str(SHOTS / "creator-review.png"), full_page=True)
        page.click("#skfine")  # dismissed: it does not come back for this picture
        assert not page.is_visible("#skreview")
        assert page.evaluate("document.querySelector('#howvid').paused")
        page.click("#skok")  # and nothing was blocked
        page.wait_for_selector("#mesh:not([hidden])")
    finally:
        svc.validator = original


def test_redraw_with_help_opens_the_pad_with_a_tracing_guide(page, base_url, tmp_path):
    svc = app.dependency_overrides[get_service]()
    original, svc.validator = svc.validator, PoseInkValidator(always_flag_model(0.9, 0.9))
    try:
        page.goto(base_url + "/creator.html")
        to_frame(page, png(Spec("dress", 2, 2, seed=5), tmp_path, "ok.png"))
        zoom_in_to_character(page)
        page.click("#fcontinue")
        page.wait_for_selector("#skreview:not([hidden])")
        page.click("#skretry")
        page.wait_for_selector("#choose:not([hidden])")
        assert page.is_visible("#pane-draw") and page.is_visible("#guideNote")
        guide = page.evaluate("document.querySelector('#pad').style.backgroundImage")
        assert "trace-person.png" in guide
        assert page.is_disabled("#check")  # the guide is not part of the drawing
    finally:
        svc.validator = original


def test_tapping_a_joint_shows_its_name_and_does_not_move_it(page, base_url, tmp_path):
    page.goto(base_url + "/creator.html")
    to_frame(page, png(Spec("dress", 2, 2, seed=5), tmp_path, "ok.png"))
    zoom_in_to_character(page)
    page.click("#fcontinue")
    page.wait_for_selector("#skeleton:not([hidden])")
    knee = page.locator("circle[data-joint=left_knee]")
    before = (knee.get_attribute("cx"), knee.get_attribute("cy"))
    knee.click()
    page.wait_for_selector("#sksvg .jname")
    assert "Left knee" in (page.text_content("#sksvg .jname") or "")
    assert (knee.get_attribute("cx"), knee.get_attribute("cy")) == before
    assert knee.get_attribute("data-status") != "user_confirmed"  # a tap is not a correction


def test_drawn_character_reaches_the_frame_step(page, base_url):
    page.goto(base_url + "/creator.html")
    page.click("text=Draw here")
    assert page.is_disabled("#check")  # nothing drawn yet
    box = page.locator("#pad").bounding_box()
    cx, cy, s = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, box["width"]
    m = page.mouse

    def stroke(*pts):
        m.move(cx + pts[0][0] * s, cy + pts[0][1] * s)
        m.down()
        for x, y in pts[1:]:
            m.move(cx + x * s, cy + y * s, steps=6)
        m.up()

    stroke((0, -0.27), (0, 0.05))  # torso
    stroke((-0.2, 0.0), (0, -0.2), (0.2, 0.0))  # arms
    stroke((-0.12, 0.3), (0, 0.05), (0.12, 0.3))  # legs
    assert page.is_enabled("#check")
    page.click("#check")
    page.wait_for_selector("#frame:not([hidden])")
    assert page.is_visible("#fimg")
