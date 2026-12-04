"""Segmentation output (Meta's classical algorithm, ported) and equivalence with Meta's own code."""

import importlib.util
import os
import sys
import types
from pathlib import Path

import numpy as np
import pytest

from doodlio.pipeline.errors import SegmentationError
from doodlio.pipeline.meta_segment import mask_looks_like_background, segment
from doodlio.pipeline.settings import Settings
from doodlio.synth import Spec, render
from tests.conftest import drawing_png

AD_ROOT = os.environ.get("DOODLIO_AD_ROOT")


def test_mask_covers_the_character_and_not_the_paper():
    rgb = render(Spec("dress", 2, 2, seed=5), 600)
    m = segment(rgb)
    assert m.shape == rgb.shape[:2] and m.dtype == np.uint8
    assert set(np.unique(m)) <= {0, 255}
    frac = (m > 0).mean()
    assert 0.02 < frac < 0.6
    assert m[0, 0] == 0 and m[-1, -1] == 0  # corners are background
    ink = rgb.min(axis=2) < 90  # dark ink pixels should sit inside the (filled) mask
    assert (m[ink] > 0).mean() > 0.95


def test_blank_page_has_no_character():
    with pytest.raises(SegmentationError):
        segment(np.full((300, 300, 3), 255, np.uint8))


def test_grayscale_input_is_rejected():
    with pytest.raises(SegmentationError):
        segment(np.zeros((50, 50), np.uint8))


@pytest.mark.skipif(not AD_ROOT, reason="DOODLIO_AD_ROOT (Meta checkout) not set")
def test_identical_to_metas_own_segment_function():
    """Load Meta's examples/image_to_annotations.py and compare outputs pixel for pixel."""
    sys.modules.setdefault("requests", types.ModuleType("requests"))  # Meta imports it at top
    path = Path(AD_ROOT) / "examples" / "image_to_annotations.py"
    spec = importlib.util.spec_from_file_location("meta_i2a", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for seed, style in [(5, "dress"), (9, "stick"), (3, "boxy"), (14, "round")]:
        rgb = render(Spec(style, 2, 2, seed=seed), 600)
        assert np.array_equal(segment(rgb), mod.segment(rgb)), style


# ---- page-vs-character guard (found when the first Meta render animated a sheet of paper) ----


def _frame(zoom: float):
    from doodlio.pipeline import framing
    from doodlio.pipeline.ingest import ingest

    w = ingest(drawing_png(), Settings()).working
    t0 = framing.default_transform(w.size, 1000)
    if zoom == 1.0:
        return framing.render_frame(w, t0, 1000)
    sc = t0.scale * zoom
    t = framing.FrameTransform(sc, 500 - w.width / 2 * sc, 500 - w.height / 2 * sc)
    return framing.render_frame(w, t, 1000)


def test_whole_sheet_in_frame_is_flagged_as_background():
    from doodlio.pipeline import framing

    f = _frame(1.0)
    assert mask_looks_like_background(segment(np.asarray(f)))
    assert "background_in_frame" in framing.inspect_frame(f).warnings


def test_tight_frame_gives_a_character_mask():
    m = segment(np.asarray(_frame(1.5)))
    assert not mask_looks_like_background(m) and 0.05 < (m > 0).mean() < 0.4


def test_background_guard_edge_cases():
    assert not mask_looks_like_background(np.zeros((100, 100), np.uint8))
    full = np.full((100, 100), 255, np.uint8)
    assert mask_looks_like_background(full)
    blob = np.zeros((100, 100), np.uint8)
    blob[30:70, 30:70] = 255  # filled square bbox covers 16%: not flagged
    assert not mask_looks_like_background(blob)
