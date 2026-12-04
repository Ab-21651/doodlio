"""Train a compact limb-check forest from the cached features and export it as JSON.

    PYTHONPATH=backend:scripts python scripts/export_limb_model.py ROOT --sweep
    PYTHONPATH=backend:scripts python scripts/export_limb_model.py ROOT OUT.json \
        [--trees 30 --depth 8 --leaf 5]

Reads ``ROOT/limb_features.pkl`` (made by ``limb_checker.py features``). The model answers one
question per drawing: "ask the child to take another look?" (a missing or an extra limb, either
kind). The two thresholds are picked on grouped cross-validation over the TRAINING drawings only,
never on the test sets. ``--sweep`` compares model sizes without writing anything.
"""

from __future__ import annotations

import argparse
import pickle
import sys
from pathlib import Path

import limb_checker as lc
import numpy as np

from doodlio.pipeline.limb_model import Forest, LimbModel


def load(root: Path):
    cache = pickle.loads((root / "limb_features.pkl").read_bytes())
    manifest = lc.build_manifest(root)
    images = [r for r in manifest if "error" not in cache.get(r["key"], {"error": 1})]
    parts = [(r, p, f) for r in images for p, f in cache[r["key"]].get("_parts", {}).items()]
    names = sorted(parts[0][2])
    x = np.array([[f[k] for k in names] for _, _, f in parts])
    return images, parts, names, x


def image_scores(parts, idx, pm, pe) -> dict[str, tuple[float, float]]:
    out: dict[str, tuple[float, float]] = {}
    for i, a, b in zip(idx, pm, pe, strict=True):
        k = parts[i][0]["key"]
        old = out.get(k, (0.0, 0.0))
        out[k] = (max(old[0], a), max(old[1], b))
    return out


def flag_metrics(truth: dict[str, str], scores, tm: float, te: float) -> tuple[int, int, int, int]:
    tp = fn = fp = tn = 0
    for k, (a, b) in scores.items():
        flagged, problem = a >= tm or b >= te, truth[k] != "ok"
        tp += flagged and problem
        fn += (not flagged) and problem
        fp += flagged and not problem
        tn += (not flagged) and not problem
    return tp, fn, fp, tn


def best_thresholds(truth, scores) -> tuple[float, float, float]:
    grid = [round(t, 2) for t in np.arange(0.2, 0.85, 0.05)]
    best = (0.5, 0.5, -1.0)
    for tm in grid:
        for te in grid:
            tp, fn, fp, tn = flag_metrics(truth, scores, tm, te)
            bal = 0.5 * tp / max(tp + fn, 1) + 0.5 * tn / max(tn + fp, 1)
            if bal > best[2]:
                best = (tm, te, bal)
    return best


def run(root: Path, trees: int, depth: int | None, leaf: int, write: Path | None) -> None:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.model_selection import GroupKFold, cross_val_predict

    images, parts, names, x = load(root)
    truth = {r["key"]: r["cls"] for r in images}
    usable = np.array([r["parts"] is not None for r, _, _ in parts])
    train = np.array([r["split"] == "train" for r, _, _ in parts]) & usable
    miss = np.array(
        [int(r["cls"] == "missing_limb" and p in (r["parts"] or [])) for r, p, _ in parts]
    )
    extra = np.array(
        [int(r["cls"] == "extra_limb" and p in (r["parts"] or [])) for r, p, _ in parts]
    )
    groups = np.array([r["source"] for r, _, _ in parts])

    def forest() -> RandomForestClassifier:
        return RandomForestClassifier(
            n_estimators=trees,
            max_depth=depth,
            min_samples_leaf=leaf,
            class_weight="balanced_subsample",
            random_state=0,
            n_jobs=-1,
        )

    tr = np.nonzero(train)[0]
    cv = GroupKFold(n_splits=5)
    pm = cross_val_predict(
        forest(), x[tr], miss[tr], groups=groups[tr], cv=cv, method="predict_proba"
    )[:, 1]
    pe = cross_val_predict(
        forest(), x[tr], extra[tr], groups=groups[tr], cv=cv, method="predict_proba"
    )[:, 1]
    tm, te, cv_bal = best_thresholds(truth, image_scores(parts, tr, pm, pe))
    rf_m, rf_e = forest().fit(x[tr], miss[tr]), forest().fit(x[tr], extra[tr])
    fm, fe = Forest.from_sklearn(rf_m), Forest.from_sklearn(rf_e)
    diff = max(
        float(np.abs(fm.predict_proba(x) - rf_m.predict_proba(x)[:, 1]).max()),
        float(np.abs(fe.predict_proba(x) - rf_e.predict_proba(x)[:, 1]).max()),
    )
    model = LimbModel(names, fm, fe, (tm, te), {})
    size_kb = len(model.to_json()) / 1024
    te_idx = np.array([i for i, (r, _, _) in enumerate(parts) if r["split"] == "test"])
    sc = image_scores(parts, te_idx, fm.predict_proba(x[te_idx]), fe.predict_proba(x[te_idx]))
    out = {}
    for label, sel in (("test39", lambda k: True), ("real18", lambda k: "/labelled/new" not in k)):
        s = {k: v for k, v in sc.items() if sel(k)}
        tp, fn, fp, tn = flag_metrics(truth, s, tm, te)
        out[label] = f"caught {tp}/{tp + fn}, false alarms {fp}/{fp + tn}"
    print(
        f"trees={trees:3d} depth={depth} leaf={leaf}: thresholds {tm}/{te}  CV bal {cv_bal:.2f}  "
        f"size {size_kb:6.0f} KB  numpy-vs-sklearn max diff {diff:.4f}  test39: {out['test39']}"
    )
    if write:
        model.meta = {
            "trained": "see docs/limb_checker_results.md",
            "trees": trees,
            "max_depth": depth,
            "min_samples_leaf": leaf,
            "cv_balanced_accuracy": cv_bal,
            "train_part_rows": int(train.sum()),
            "note": "trained on edits of Meta Amateur Drawings (CC BY-NC 4.0) and the "
            "team's own drawings; research use",
        }
        write.write_text(model.to_json())
        print("wrote", write, f"{write.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("out", type=Path, nargs="?")
    ap.add_argument("--sweep", action="store_true")
    ap.add_argument("--trees", type=int, default=30)
    ap.add_argument("--depth", type=int, default=8)
    ap.add_argument("--leaf", type=int, default=5)
    a = ap.parse_args()
    if a.sweep:
        for t, d, lf in ((300, None, 3), (60, 10, 3), (30, 8, 5), (20, 6, 8), (12, 5, 10)):
            run(a.root, t, d, lf, None)
    elif a.out:
        run(a.root, a.trees, a.depth, a.leaf, a.out)
    else:
        sys.exit("give OUT.json or --sweep")
