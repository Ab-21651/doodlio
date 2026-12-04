"""The numpy forest must reproduce scikit-learn exactly, and the bundled model must load."""

from __future__ import annotations

import numpy as np
import pytest

from doodlio.pipeline.limb_model import BUNDLED_MODEL_NAME, Forest, LimbModel
from doodlio.pipeline.pose_ink_validator import BUNDLED_MODEL


def toy_forest(p: float) -> Forest:
    """One tree, split on feature 0 at 0.5: left leaf P=p, right leaf P=1-p."""
    return Forest.from_json(
        [
            {
                "feature": [0, -1, -1],
                "threshold": [0.5, 0.0, 0.0],
                "left": [1, -1, -1],
                "right": [2, -1, -1],
                "p": [0.5, p, 1 - p],
            }
        ]
    )


def test_forest_follows_the_splits():
    f = toy_forest(0.9)
    assert f.predict_proba(np.array([[0.2], [0.8]])).tolist() == pytest.approx([0.9, 0.1])


def test_json_round_trip_keeps_predictions(tmp_path):
    m = LimbModel(["a", "b"], toy_forest(0.8), toy_forest(0.3), (0.5, 0.6), {"x": 1})
    path = tmp_path / "m.json"
    path.write_text(m.to_json())
    back = LimbModel.load(path)
    assert back.features == ["a", "b"] and back.thresholds == (0.5, 0.6) and back.meta == {"x": 1}
    parts = {"head": {"a": 0.2, "b": 0.0}, "l_arm": {"a": 0.9, "b": 0.0}}
    assert back.score(parts) == pytest.approx(m.score(parts))


def test_needs_review_uses_either_threshold():
    parts = {"head": {"a": 0.2}}
    assert LimbModel(["a"], toy_forest(0.9), toy_forest(0.1), (0.5, 0.5), {}).needs_review(parts)[0]
    assert LimbModel(["a"], toy_forest(0.1), toy_forest(0.9), (0.5, 0.5), {}).needs_review(parts)[0]
    assert not LimbModel(["a"], toy_forest(0.1), toy_forest(0.1), (0.5, 0.5), {}).needs_review(
        parts
    )[0]


def test_numpy_forest_matches_scikit_learn():
    ensemble = pytest.importorskip("sklearn.ensemble")
    rng = np.random.default_rng(0)
    x = rng.random((400, 6))
    y = ((x[:, 0] + x[:, 3] * x[:, 4]) > 0.9).astype(int)
    rf = ensemble.RandomForestClassifier(n_estimators=15, max_depth=6, random_state=0).fit(x, y)
    mine = Forest.from_json(Forest.from_sklearn(rf).to_json())  # through the JSON the app reads
    assert np.abs(mine.predict_proba(x) - rf.predict_proba(x)[:, 1]).max() < 0.02


def test_bundled_model_loads():
    assert BUNDLED_MODEL.name == BUNDLED_MODEL_NAME and BUNDLED_MODEL.exists()
    m = LimbModel.load(BUNDLED_MODEL)
    assert len(m.features) == 21 and len(m.missing.trees) == 20 and len(m.extra.trees) == 20
    assert all(0 < t < 1 for t in m.thresholds)
