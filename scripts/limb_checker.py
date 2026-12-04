"""Train and evaluate the limb checker: ok / missing_limb / extra_limb / not_a_person.

    PYTHONPATH=backend:scripts python scripts/limb_checker.py features ROOT   # slow: pose per image
    PYTHONPATH=backend:scripts python scripts/limb_checker.py train ROOT

ROOT holds ``labelled/sorted/<class>/`` (real, hand-labelled), ``labelled/new`` + ``labelled/new5``
(the team's own hand edits of one drawing: TEST only) and ``variants/`` (synthetic, from
``make_limb_variants.py``: TRAIN only).

Why pose-aware features: the pose model keeps predicting a confident bone where a limb was erased,
so "is there ink along this bone?" and "is there ink the skeleton does not explain?" are the
signals. Split rules (no leakage): split by SOURCE drawing; synthetic siblings of a held-out
drawing are dropped; the two drawings the hand edits come from are test-only.
"""

from __future__ import annotations

import csv
import json
import pickle
import sys
import time
from pathlib import Path

import cv2
import make_limb_variants as mv
import numpy as np
from PIL import Image

from doodlio.pipeline.meta_segment import segment

CLASSES = ["ok", "missing_limb", "extra_limb", "not_a_person"]
HAND_SOURCES = {"okay_18", "okay_01"}  # the drawings behind the team's hand-made edits
ARMS = {"l_arm": (5, 7, 9), "r_arm": (6, 8, 10)}
LEGS = {"l_leg": (11, 13, 15), "r_leg": (12, 14, 16)}


def build_manifest(root: Path) -> list[dict]:
    rows = []
    parts_of: dict[str, list[str]] = {}
    for vdir in ("variants", "variants_meta"):
        manifest = root / vdir / "manifest.csv"
        if manifest.exists():
            for line in csv.DictReader(manifest.open()):
                parts_of[f"{vdir}/{line['file']}"] = [x for x in line["parts"].split("+") if x]
    real = {c: sorted((root / "labelled/sorted" / c).glob("*.png")) for c in CLASSES}
    ok_stems = [p.stem for p in real["ok"]]
    test_ok = HAND_SOURCES | {s for i, s in enumerate(ok_stems) if i % 3 == 1}
    for cls, files in real.items():
        for i, p in enumerate(files):
            test = p.stem in test_ok if cls == "ok" else i % 2 == 1
            rows.append(
                dict(
                    path=str(p),
                    key=str(p),
                    cls=cls,
                    split="test" if test else "train",
                    origin="real",
                    source=p.stem,
                    frame=True,
                    parts=[] if cls == "ok" else None,
                )
            )
    # variants/: edits of the team's own drawings; variants_meta/: edits of Meta Amateur Drawings
    for vdir in ("variants", "variants_meta"):
        for p in sorted((root / vdir).glob("*/*.png")):
            stem, variant = p.stem.split("__", 1)
            if vdir == "variants" and (variant == "orig" or stem in test_ok):
                continue  # the real original is used instead / no leakage
            rows.append(
                dict(
                    path=str(p),
                    key=str(p),
                    cls=p.parent.name,
                    split="train",
                    origin="synthetic" if vdir == "variants" else "meta",
                    source=stem,
                    frame=False,
                    parts=parts_of.get(f"{vdir}/{p.parent.name}/{p.name}", []),
                )
            )
    for folder, pattern, cls in (
        ("labelled/new", "n*.png", "missing_limb"),
        ("labelled/new5", "x*.png", "extra_limb"),
    ):
        for p in sorted((root / folder).glob(pattern)):
            rows.append(
                dict(
                    path=str(p),
                    key=str(p),
                    cls=cls,
                    split="test",
                    origin="hand",
                    source="hand_edits",
                    frame=True,
                    parts=None,
                )
            )
    # the ok class is small: a few slightly rotated / scaled copies of each training ok drawing
    for r in [r for r in rows if r["cls"] == "ok" and r["split"] == "train"]:
        for k, aug in enumerate(((-6, 0.95), (6, 1.05), (0, 0.9))):
            rows.append({**r, "key": f"{r['path']}#aug{k}", "origin": "aug", "aug": aug})
    return rows


def ink_map(frame: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY).astype(np.int16)
    return g < cv2.blur(g.astype(np.uint8), (51, 51)).astype(np.int16) - 14


def polyline_cover(pts: list[np.ndarray], cover: np.ndarray, n: int = 40) -> float:
    samples = []
    for a, b in zip(pts[:-1], pts[1:], strict=True):
        ts = np.linspace(0, 1, n // (len(pts) - 1), endpoint=False)
        samples += [a + (b - a) * t for t in ts]
    xy = np.clip(np.round(np.array(samples)).astype(int), 0, mv.FRAME - 1)
    return float(cover[xy[:, 1], xy[:, 0]].mean())


def features(frame: np.ndarray, kp: np.ndarray | None) -> dict[str, float]:
    if kp is None:
        return {"no_pose": 1.0}
    mask = segment(frame) > 0
    ink = ink_map(frame)
    ink_d = cv2.dilate(ink.astype(np.uint8), np.ones((11, 11), np.uint8)).astype(bool)
    mask_d = cv2.dilate(mask.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
    reg = mv.regions(kp, mask)
    area = max(int(mask.sum()), 1)
    ys, xs = np.nonzero(mask)
    size = float(max(np.ptp(ys), np.ptp(xs), 1)) if len(xs) else 1.0
    p = kp[:, :2]
    out: dict[str, float] = {"no_pose": 0.0}
    to_ink = cv2.distanceTransform((~ink).astype(np.uint8), cv2.DIST_L2, 3)

    def at(pt: np.ndarray) -> tuple[int, int]:
        return int(np.clip(pt[1], 0, mv.FRAME - 1)), int(np.clip(pt[0], 0, mv.FRAME - 1))

    def limb_stats(group: dict, prefix: str) -> None:
        per = []
        for name, (a, b, c) in group.items():
            pts = [p[a], p[b], p[c]]
            length = float(np.linalg.norm(p[a] - p[b]) + np.linalg.norm(p[b] - p[c]))
            per.append(
                {
                    "score_min": min(kp[b, 2], kp[c, 2]),
                    "score_end": kp[c, 2],
                    "end_ink_dist": float(to_ink[at(p[c])]) / size,
                    "mid_ink_dist": float(to_ink[at(p[b])]) / size,
                    "end_in_mask": float(mask_d[at(p[c])]),
                    "len": length / size,
                    "cov_ink": polyline_cover(pts, ink_d),
                    "cov_mask": polyline_cover(pts, mask_d),
                    "region": reg[name].sum() / area,
                    "inkdens": ink[reg[name]].sum() / (length + 1.0),
                }
            )
        for k in per[0]:  # side-agnostic: sorted pair
            lo, hi = sorted(d[k] for d in per)
            out[f"{prefix}_{k}_lo"], out[f"{prefix}_{k}_hi"] = float(lo), float(hi)

    limb_stats(ARMS, "arm")
    limb_stats(LEGS, "leg")
    nose = p[mv.NOSE]
    out["nose_score"] = float(kp[mv.NOSE, 2])
    out["head_region"] = reg["head"].sum() / area
    out["head_inkdens"] = float(ink[reg["head"]].sum() / (size + 1.0))
    out["torso_region"] = reg["torso"].sum() / area
    out["mask_share"] = area / (mv.FRAME**2)
    out["aspect"] = float(np.ptp(ys) / max(np.ptp(xs), 1)) if len(xs) else 0.0
    cnts, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hull = cv2.contourArea(cv2.convexHull(max(cnts, key=cv2.contourArea))) if cnts else 1.0
    out["solidity"] = area / max(hull, 1.0)
    out["kp_mean"], out["kp_min"] = float(kp[:, 2].mean()), float(kp[:, 2].min())
    out["kp_spread"] = float(np.hypot(*(p.std(axis=0))) / size)
    out["nose_in_mask"] = float(mask_d[at(nose)])
    out["nose_ink_dist"] = float(to_ink[at(nose)]) / size
    # bone segments, each with its own distance map (gives "ink the skeleton does not explain")
    neck, hips = (p[5] + p[6]) / 2, (p[11] + p[12]) / 2
    py, px = np.mgrid[0 : mv.FRAME, 0 : mv.FRAME].astype(np.float32)
    named = {
        "torso": (neck, hips),
        "shoulders": (p[5], p[6]),
        "hips": (p[11], p[12]),
        "neck": (neck, p[mv.NOSE]),
    }
    for lname, (a, b, c) in {**ARMS, **LEGS}.items():
        named[lname + "_u"], named[lname + "_l"] = (p[a], p[b]), (p[b], p[c])
    dm = {k: mv.seg_dist(px, py, *v) for k, v in named.items()}
    nd = np.minimum.reduce(list(dm.values()))
    n_ink = max(int(ink.sum()), 1)
    for t in (0.04, 0.07, 0.11):
        out[f"unexplained_{t}"] = float(ink[nd > t * size].sum() / n_ink)
    n_cc, _, stats, _ = cv2.connectedComponentsWithStats(ink_d.astype(np.uint8))
    out["n_components"] = float(min(int((stats[1:, cv2.CC_STAT_AREA] > 150).sum()), 10))

    # one feature row per body part: the unit the validator reports on (joint ok / absent)
    ctx = {
        "kp_mean": out["kp_mean"],
        "mask_share": out["mask_share"],
        "solidity": out["solidity"],
        "ink_per_size": n_ink / size**2,
        "n_components": out["n_components"],
    }

    def disc(pt: np.ndarray, r: float) -> np.ndarray:
        return np.hypot(px - pt[0], py - pt[1]) <= r * size

    parts = {}
    for lname, (a, b, c) in {**ARMS, **LEGS}.items():
        length = float(np.linalg.norm(p[a] - p[b]) + np.linalg.norm(p[b] - p[c]))
        near_root = disc(p[a], 0.3) & (nd > 0.06 * size)
        parts[lname] = {
            "kind": 0.0 if lname in ARMS else 1.0,
            "score_min": float(min(kp[b, 2], kp[c, 2])),
            "score_end": float(kp[c, 2]),
            "end_ink_dist": float(to_ink[at(p[c])]) / size,
            "mid_ink_dist": float(to_ink[at(p[b])]) / size,
            "end_in_mask": float(mask_d[at(p[c])]),
            "len": length / size,
            "cov_ink": polyline_cover([p[a], p[b], p[c]], ink_d),
            "cov_mask": polyline_cover([p[a], p[b], p[c]], mask_d),
            "region": reg[lname].sum() / area,
            "inkdens": ink[reg[lname]].sum() / (length + 1.0),
            "region_ink_share": ink[reg[lname]].sum() / n_ink,
            "band_ink": ink[np.minimum(dm[lname + "_u"], dm[lname + "_l"]) <= 0.05 * size].sum()
            / (length + 1.0),
            "end_disc_ink": float(ink[disc(p[c], 0.06)].mean()),
            "unexp_root": ink[near_root].sum() / n_ink,
            "unexp_root_abs": ink[near_root].sum() / size,
        }
    parts["head"] = {
        "kind": 2.0,
        "score_min": float(kp[mv.NOSE, 2]),
        "score_end": float(kp[mv.NOSE, 2]),
        "end_ink_dist": out["nose_ink_dist"],
        "mid_ink_dist": 0.0,
        "end_in_mask": out["nose_in_mask"],
        "len": 0.0,
        "cov_ink": 0.0,
        "cov_mask": 0.0,
        "region": out["head_region"],
        "inkdens": out["head_inkdens"],
        "region_ink_share": ink[reg["head"]].sum() / n_ink,
        "band_ink": 0.0,
        "end_disc_ink": float(ink[disc(nose, 0.06)].mean()),
        "unexp_root": 0.0,
        "unexp_root_abs": 0.0,
    }
    out["_parts"] = {k: {**v, **ctx} for k, v in parts.items()}
    return out


def extract(root: Path) -> None:
    cache_path = root / "limb_features.pkl"
    cache = pickle.loads(cache_path.read_bytes()) if cache_path.exists() else {}
    rows = build_manifest(root)
    t0 = time.time()
    for i, r in enumerate(rows):
        if r["key"] in cache:
            continue
        try:
            frame = (
                mv.to_frame(Path(r["path"]))
                if r["frame"]
                else np.asarray(Image.open(r["path"]).convert("RGB"))
            )
            if "aug" in r:
                ang, sc = r["aug"]
                m = cv2.getRotationMatrix2D((mv.FRAME / 2, mv.FRAME / 2), ang, sc)
                frame = cv2.warpAffine(
                    frame, m, (mv.FRAME, mv.FRAME), borderMode=cv2.BORDER_REPLICATE
                )
            try:
                kp = mv.pose(frame, "http://127.0.0.1:8080")
            except ValueError:
                kp = None
            cache[r["key"]] = features(frame, kp)
        except Exception as exc:  # noqa: BLE001 - keep going, report at the end
            cache[r["key"]] = {"error": str(exc)}
        if i % 20 == 0:
            cache_path.write_bytes(pickle.dumps(cache))
            print(f"{i}/{len(rows)} {time.time() - t0:.0f}s", flush=True)
    cache_path.write_bytes(pickle.dumps(cache))
    bad = [k for k, v in cache.items() if "error" in v]
    print(f"done: {len(cache)} images, {len(bad)} errors", bad[:5])


def evaluate(name, y_true, y_pred) -> dict:
    n = len(y_true)
    cm = [
        [sum(1 for t, q in zip(y_true, y_pred, strict=True) if t == a and q == b) for b in CLASSES]
        for a in CLASSES
    ]
    recall = {a: (cm[i][i] / sum(cm[i]) if sum(cm[i]) else None) for i, a in enumerate(CLASSES)}
    acc = sum(cm[i][i] for i in range(len(CLASSES))) / max(n, 1)
    print(f"\n== {name}: n={n} accuracy={acc:.2f}")
    print("recall per class:", {k: (None if v is None else round(v, 2)) for k, v in recall.items()})
    print("confusion (rows=true, cols=pred):", CLASSES)
    for a, row in zip(CLASSES, cm, strict=True):
        print(f"  {a:13s}", row)
    seen = [v for v in recall.values() if v is not None]
    bal = sum(seen) / max(len(seen), 1)
    print(f"balanced accuracy (mean class recall): {bal:.2f}")
    return {"n": n, "accuracy": acc, "balanced_accuracy": bal, "recall": recall, "confusion": cm}


def train_image(root: Path) -> None:
    import joblib
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold, cross_val_predict
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    cache = pickle.loads((root / "limb_features.pkl").read_bytes())
    rows = [r for r in build_manifest(root) if "error" not in cache.get(r["key"], {"error": 1})]
    names = sorted({k for r in rows for k in cache[r["key"]] if k != "_parts"} - {"no_pose"}) + [
        "no_pose"
    ]
    X = np.array([[cache[r["key"]].get(k, 0.0) for k in names] for r in rows])
    y = np.array([r["cls"] for r in rows])
    split = np.array([r["split"] for r in rows])
    origin = np.array([r["origin"] for r in rows])
    groups = np.array([r["source"] for r in rows])
    # "not a person" has too few examples to learn; it is only reported on the test side
    tr, te = (split == "train") & (y != "not_a_person"), split == "test"
    print(
        f"train {tr.sum()} (synthetic {(origin[tr] == 'synthetic').sum()}, "
        f"real {(origin[tr] == 'real').sum()}, aug {(origin[tr] == 'aug').sum()}); "
        f"test {te.sum()} "
        f"(hand {(origin[te] == 'hand').sum()}, real {(origin[te] == 'real').sum()})"
    )
    print("train per class:", {c: int((y[tr] == c).sum()) for c in CLASSES})
    print("test per class: ", {c: int((y[te] == c).sum()) for c in CLASSES})

    models = {
        "random_forest": RandomForestClassifier(
            n_estimators=400, min_samples_leaf=2, class_weight="balanced_subsample", random_state=0
        ),
        "logistic": make_pipeline(
            StandardScaler(), LogisticRegression(max_iter=2000, C=0.5, class_weight="balanced")
        ),
    }
    results: dict = {"features": names}
    cv = GroupKFold(n_splits=5)
    for mname, model in models.items():
        pred_cv = cross_val_predict(model, X[tr], y[tr], groups=groups[tr], cv=cv)
        results[f"{mname}/train_cv"] = evaluate(
            f"{mname}: grouped 5-fold CV on TRAIN", y[tr], pred_cv
        )
        model.fit(X[tr], y[tr])
        pred = model.predict(X)
        for gname, sel in (
            ("all test", te),
            ("hand-made edits (2 source drawings)", te & (origin == "hand")),
            ("real drawings", te & (origin == "real")),
        ):
            results[f"{mname}/{gname}"] = evaluate(f"{mname}: {gname}", y[sel], pred[sel])
    # baseline: the pose model's own confidence, "problem if any limb end is unsure"
    idx = {k: i for i, k in enumerate(names)}
    sc = np.minimum.reduce([X[:, idx[f"{g}_score_min_lo"]] for g in ("arm", "leg")])
    base = np.where(sc < 0.5, "missing_limb", "ok")
    sel = te & np.isin(y, ["ok", "missing_limb", "extra_limb"])
    results["baseline/pose_confidence"] = evaluate(
        "baseline: pose confidence < 0.5 => missing_limb (test ok/missing/extra)", y[sel], base[sel]
    )
    rf = models["random_forest"]
    top = sorted(zip(rf.feature_importances_, names, strict=True), reverse=True)[:12]
    print("\ntop features:", [(n, round(float(v), 3)) for v, n in top])
    joblib.dump({"model": rf, "features": names, "classes": CLASSES}, root / "limb_checker.joblib")
    (root / "limb_checker_results.json").write_text(json.dumps(results, indent=1, default=float))
    print("saved limb_checker.joblib and limb_checker_results.json")


def train(root: Path) -> None:
    """Per-part checker: P(part absent) and P(extra limb at this part), then image-level verdict."""
    import joblib
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.model_selection import GroupKFold, cross_val_predict

    cache = pickle.loads((root / "limb_features.pkl").read_bytes())
    images = [r for r in build_manifest(root) if "error" not in cache.get(r["key"], {"error": 1})]
    parts = [(r, part, f) for r in images for part, f in cache[r["key"]].get("_parts", {}).items()]
    pn = sorted(parts[0][2])
    X = np.array([[f[k] for k in pn] for _, _, f in parts])
    usable = np.array([r["parts"] is not None for r, _, _ in parts])
    train_m = np.array([r["split"] == "train" for r, _, _ in parts]) & usable
    miss = np.array(
        [int(r["cls"] == "missing_limb" and part in (r["parts"] or [])) for r, part, _ in parts]
    )
    extra = np.array(
        [int(r["cls"] == "extra_limb" and part in (r["parts"] or [])) for r, part, _ in parts]
    )
    groups = np.array([r["source"] for r, _, _ in parts])
    print(
        f"part rows: train {train_m.sum()} (absent {miss[train_m].sum()}, "
        f"extra {extra[train_m].sum()}), all {len(parts)}"
    )

    def forest() -> RandomForestClassifier:
        return RandomForestClassifier(
            n_estimators=300, min_samples_leaf=3, random_state=0, class_weight="balanced_subsample"
        )

    # grouped CV on the training drawings -> honest part probabilities -> pick the two thresholds
    cv = GroupKFold(n_splits=5)
    pm_cv = cross_val_predict(
        forest(), X[train_m], miss[train_m], groups=groups[train_m], cv=cv, method="predict_proba"
    )[:, 1]
    pe_cv = cross_val_predict(
        forest(), X[train_m], extra[train_m], groups=groups[train_m], cv=cv, method="predict_proba"
    )[:, 1]

    def verdicts(idx: np.ndarray, pm: np.ndarray, pe: np.ndarray, tm: float, te: float) -> dict:
        best: dict[str, list] = {}
        for i, a, b in zip(idx, pm, pe, strict=True):
            k = parts[i][0]["key"]
            best.setdefault(k, [0.0, 0.0])
            best[k] = [max(best[k][0], a), max(best[k][1], b)]
        out = {}
        for k, (a, b) in best.items():
            m, e = a >= tm, b >= te
            out[k] = (
                "missing_limb" if m and (not e or a / tm >= b / te) else "extra_limb" if e else "ok"
            )
        return out

    truth = {r["key"]: r["cls"] for r in images}
    tr_idx = np.nonzero(train_m)[0]
    grid = [round(t, 2) for t in np.arange(0.25, 0.8, 0.05)]
    best_t, best_score = (0.5, 0.5), -1.0
    for tm in grid:
        for te in grid:
            v = verdicts(tr_idx, pm_cv, pe_cv, tm, te)
            rec = [np.mean([v[k] == c for k in v if truth[k] == c]) for c in CLASSES[:3]]
            if np.mean(rec) > best_score:
                best_t, best_score = (tm, te), float(np.mean(rec))
    tm, te = best_t
    print(f"thresholds from CV: absent>={tm}, extra>={te} (CV balanced accuracy {best_score:.2f})")
    results: dict = {"thresholds": best_t, "part_features": pn}
    v = verdicts(tr_idx, pm_cv, pe_cv, tm, te)
    ks = list(v)
    results["cv_train"] = evaluate(
        "per-part model: grouped CV on TRAIN drawings", [truth[k] for k in ks], [v[k] for k in ks]
    )

    rf_m, rf_e = forest().fit(X[train_m], miss[train_m]), forest().fit(X[train_m], extra[train_m])
    all_idx = np.arange(len(parts))
    pm, pe = rf_m.predict_proba(X)[:, 1], rf_e.predict_proba(X)[:, 1]
    v_all = verdicts(all_idx, pm, pe, tm, te)
    for r in images:  # no skeleton at all => not a person
        if "_parts" not in cache[r["key"]]:
            v_all[r["key"]] = "not_a_person"
    for gname, sel in (
        ("all test", lambda r: r["split"] == "test"),
        ("hand-made edits (2 source drawings)", lambda r: r["origin"] == "hand"),
        ("real drawings", lambda r: r["split"] == "test" and r["origin"] == "real"),
    ):
        ks = [r["key"] for r in images if sel(r)]
        results[f"test/{gname}"] = evaluate(
            f"per-part model: {gname}", [truth[k] for k in ks], [v_all[k] for k in ks]
        )
    top = sorted(zip(rf_m.feature_importances_, pn, strict=True), reverse=True)[:8]
    print("absent-limb top features:", [(n, round(float(x), 3)) for x, n in top])
    top = sorted(zip(rf_e.feature_importances_, pn, strict=True), reverse=True)[:8]
    print("extra-limb top features:", [(n, round(float(x), 3)) for x, n in top])
    joblib.dump(
        {"missing": rf_m, "extra": rf_e, "part_features": pn, "thresholds": best_t},
        root / "limb_checker_parts.joblib",
    )
    (root / "limb_checker_parts_results.json").write_text(
        json.dumps(results, indent=1, default=float)
    )
    print("saved limb_checker_parts.joblib and limb_checker_parts_results.json")


if __name__ == "__main__":
    cmd, root = sys.argv[1], Path(sys.argv[2])
    {"features": extract, "train": train, "train_image": train_image}[cmd](root)
