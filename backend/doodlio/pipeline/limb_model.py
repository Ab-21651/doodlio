"""A small random forest that runs on numpy alone (no scikit-learn at runtime).

``scripts/export_limb_model.py`` trains scikit-learn forests offline and writes them as JSON; the
app loads that JSON here. Two forests share one feature row per body part: P(this part is missing)
and P(an extra limb hangs off this part). A drawing is flagged for another look when either
probability, maximised over the five body parts, reaches its threshold.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

LEAF = -1
BUNDLED_MODEL_NAME = "limb_checker.json"


@dataclass
class Forest:
    """Trees as parallel arrays: ``feature`` is -1 on a leaf, ``p`` is P(class 1) at every node."""

    trees: list[dict[str, np.ndarray]]

    def predict_proba(self, x: np.ndarray) -> np.ndarray:
        """P(class 1) for each row of ``x`` (n, n_features)."""
        # scikit-learn compares float32 features against the thresholds; do the same
        x = np.atleast_2d(np.asarray(x, dtype=np.float32)).astype(np.float64)
        rows = np.arange(len(x))
        total = np.zeros(len(x))
        for t in self.trees:
            node = np.zeros(len(x), dtype=np.int64)
            while True:
                feat = t["feature"][node]
                active = feat != LEAF
                if not active.any():
                    break
                go_left = x[rows, np.where(active, feat, 0)] <= t["threshold"][node]
                nxt = np.where(go_left, t["left"][node], t["right"][node])
                node = np.where(active, nxt, node)
            total += t["p"][node]
        return total / len(self.trees)

    @classmethod
    def from_sklearn(cls, forest) -> Forest:
        trees = []
        for est in forest.estimators_:
            t = est.tree_
            value = t.value[:, 0, :]
            trees.append(
                {
                    "feature": np.where(t.children_left == LEAF, LEAF, t.feature).astype(np.int64),
                    "threshold": t.threshold.astype(np.float64),
                    "left": t.children_left.astype(np.int64),
                    "right": t.children_right.astype(np.int64),
                    "p": (value[:, 1] / value.sum(axis=1)).astype(np.float64),
                }
            )
        return cls(trees)

    def to_json(self) -> list[dict]:
        return [
            {
                "feature": t["feature"].tolist(),
                "threshold": [float(f"{v:.7g}") for v in t["threshold"]],
                "left": t["left"].tolist(),
                "right": t["right"].tolist(),
                "p": [round(float(v), 3) for v in t["p"]],
            }
            for t in self.trees
        ]

    @classmethod
    def from_json(cls, data: list[dict]) -> Forest:
        return cls(
            [
                {
                    "feature": np.asarray(t["feature"], dtype=np.int64),
                    "threshold": np.asarray(t["threshold"], dtype=np.float64),
                    "left": np.asarray(t["left"], dtype=np.int64),
                    "right": np.asarray(t["right"], dtype=np.int64),
                    "p": np.asarray(t["p"], dtype=np.float64),
                }
                for t in data
            ]
        )


@dataclass
class LimbModel:
    features: list[str]
    missing: Forest
    extra: Forest
    thresholds: tuple[float, float]  # (missing, extra)
    meta: dict

    def score(self, parts: dict[str, dict[str, float]]) -> tuple[float, float]:
        """(max P(missing), max P(extra)) over the body parts of one drawing."""
        x = np.array([[p[k] for k in self.features] for p in parts.values()])
        return float(self.missing.predict_proba(x).max()), float(self.extra.predict_proba(x).max())

    def needs_review(self, parts: dict[str, dict[str, float]]) -> tuple[bool, float, float]:
        pm, pe = self.score(parts)
        return pm >= self.thresholds[0] or pe >= self.thresholds[1], pm, pe

    def to_json(self) -> str:
        return json.dumps(
            {
                "features": self.features,
                "thresholds": list(self.thresholds),
                "meta": self.meta,
                "missing": self.missing.to_json(),
                "extra": self.extra.to_json(),
            },
            separators=(",", ":"),
        )

    @classmethod
    def load(cls, path: Path | str) -> LimbModel:
        d = json.loads(Path(path).read_text())
        return cls(
            d["features"],
            Forest.from_json(d["missing"]),
            Forest.from_json(d["extra"]),
            (float(d["thresholds"][0]), float(d["thresholds"][1])),
            d.get("meta", {}),
        )
