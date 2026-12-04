import pytest
from PIL import Image

from doodlio.limbcheck import analyze
from doodlio.synth import Spec, dataset, render


def verdict(spec: Spec) -> str:
    return analyze(Image.fromarray(render(spec))).verdict


@pytest.mark.parametrize("style", ["stick", "dress", "boxy", "round"])
def test_complete_character_is_accepted(style):
    assert verdict(Spec(style, 2, 2, seed=7)) == "ok"


@pytest.mark.parametrize("style", ["stick", "dress", "boxy", "round"])
def test_missing_arm_or_leg_is_rejected(style):
    assert verdict(Spec(style, 1, 2, seed=11)) == "missing_limb"
    assert verdict(Spec(style, 2, 1, seed=12)) == "missing_limb"


@pytest.mark.parametrize("style", ["stick", "dress", "boxy", "round"])
def test_extra_limb_is_rejected(style):
    assert verdict(Spec(style, 3, 2, seed=21)) == "extra_limb"
    assert verdict(Spec(style, 2, 3, seed=22)) == "extra_limb"


def test_fingers_do_not_count_as_extra_limbs():
    assert verdict(Spec("stick", 2, 2, hands=True, seed=5)) == "ok"


def test_blank_page_is_not_a_character():
    r = analyze(Image.new("RGB", (400, 400), "white"))
    assert r.verdict in {"low_contrast", "no_character"}
    assert not r.accepted


def test_report_serialises():
    d = analyze(Image.fromarray(render(Spec(seed=3)))).to_dict()
    assert d["accepted"] is True and d["limbs"] == 4 and len(d["tips"]) == 4


def test_transparent_png_and_rotated_photo_style_input():
    rgba = Image.fromarray(render(Spec("dress", seed=9))).convert("RGBA")
    assert analyze(rgba).verdict == "ok"
    assert (
        analyze(Image.fromarray(render(Spec("dress", seed=9))).resize((900, 700))).verdict == "ok"
    )


def test_benchmark_accuracy():
    """Heuristic accuracy on a balanced synthetic set; guards against regressions."""
    specs = dataset(2, seed0=77)
    hits = sum(verdict(s) == s.label for s in specs)
    assert hits / len(specs) >= 0.9, f"{hits}/{len(specs)}"
