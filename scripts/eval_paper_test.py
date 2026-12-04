"""Score the trained per-limb checker on the team's paper test figures (never trained on).

    PYTHONPATH=backend:scripts python scripts/eval_paper_test.py FIG_DIR MODEL.joblib [OUT.json]

FIG_DIR is the output of ``paper_test.py`` (images + manifest.csv). Prints a confusion matrix, the
recall of each class with a 95% Wilson interval, and the same for the plain baseline "pose
confidence < 0.5 means a limb is missing". All figures come from one drawer, so treat them as one
source group: the intervals describe sampling noise, not variation between children.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

import limb_checker as lc
import make_limb_variants as mv
import numpy as np

URL = "http://127.0.0.1:8080"
LABELS = ["ok", "missing_limb", "extra_limb", "not_a_person", "error"]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def report(name: str, truth: list[str], pred: list[str]) -> dict:
    print(f"\n== {name}: n={len(truth)}")
    print(f"{'':14s}" + "".join(f"{p[:9]:>11s}" for p in LABELS))
    res: dict = {"confusion": {}}
    for t in ("ok", "missing_limb", "extra_limb"):
        row = [
            sum(1 for a, b in zip(truth, pred, strict=True) if a == t and b == p) for p in LABELS
        ]
        res["confusion"][t] = row
        print(f"{t:14s}" + "".join(f"{v:11d}" for v in row))
    for t in ("ok", "missing_limb", "extra_limb"):
        n = sum(1 for a in truth if a == t)
        k = sum(1 for a, b in zip(truth, pred, strict=True) if a == t and b == t)
        lo, hi = wilson(k, n)
        res[t] = {"correct": k, "n": n, "ci95": [round(lo, 2), round(hi, 2)]}
        print(f"  {t:13s} recall {k}/{n} = {k / max(n, 1):.2f}   95% CI {lo:.2f}-{hi:.2f}")
    flagged = [(a != "ok", b != "ok") for a, b in zip(truth, pred, strict=True)]
    tp = sum(1 for a, b in flagged if a and b)
    fp = sum(1 for a, b in flagged if not a and b)
    fn = sum(1 for a, b in flagged if a and not b)
    tn = sum(1 for a, b in flagged if not a and not b)
    print(
        f"  any problem flagged: caught {tp}/{tp + fn}, false alarms {fp}/{fp + tn} normal drawings"
    )
    res["flag"] = {"caught": tp, "problems": tp + fn, "false_alarms": fp, "normal": fp + tn}
    return res


def flag_summary(name: str, truth: list[str], flagged: list[bool]) -> dict:
    """Prompt-only view: the app asks the child to look again, it never names a reason."""
    print(f"\n== {name}: n={len(truth)}")
    res: dict = {}
    for cls in ("ok", "missing_limb", "extra_limb"):
        n = sum(1 for t in truth if t == cls)
        k = sum(1 for t, f in zip(truth, flagged, strict=True) if t == cls and f)
        shown = n - k if cls == "ok" else k
        lo, hi = wilson(shown, n)
        what = "left alone" if cls == "ok" else "flagged"
        print(
            f"  {cls:13s} {what}: {shown}/{n} = {shown / max(n, 1):.2f}   95% CI {lo:.2f}-{hi:.2f}"
        )
        res[cls] = {"shown": shown, "n": n, "ci95": [round(lo, 2), round(hi, 2)]}
    n_bad = sum(1 for t in truth if t != "ok")
    caught = sum(1 for t, f in zip(truth, flagged, strict=True) if t != "ok" and f)
    lo, hi = wilson(caught, n_bad)
    print(
        f"  ANY problem flagged: {caught}/{n_bad} = {caught / n_bad:.2f}   95% CI {lo:.2f}-{hi:.2f}"
    )
    return res


def main_flag(fig_dir: Path, model_path: Path, out_json: Path | None) -> None:
    from doodlio.pipeline.limb_model import LimbModel

    model = LimbModel.load(model_path)
    rows = list(csv.DictReader((fig_dir / "manifest.csv").open()))
    truth, flagged, base, detail = [], [], [], []
    for r in rows:
        frame = mv.to_frame(fig_dir / r["file"])
        try:
            kp = mv.pose(frame, URL)
        except ValueError:
            kp = None
        f = lc.features(frame, kp)
        if "_parts" not in f:  # no skeleton at all: ask for another look
            fl, pm, pe, sc = True, None, None, 0.0
        else:
            fl, pm, pe = model.needs_review(f["_parts"])
            sc = min(f["_parts"][p]["score_min"] for p in ("l_arm", "r_arm", "l_leg", "r_leg"))
        truth.append(r["class"])
        flagged.append(bool(fl))
        base.append(sc < 0.5)
        detail.append(
            {
                "file": r["file"],
                "truth": r["class"],
                "flagged": bool(fl),
                "p_missing": pm,
                "p_extra": pe,
                "min_limb_score": round(float(sc), 2),
            }
        )
    result = {
        "model": flag_summary("limb checker (prompt only)", truth, flagged),
        "baseline": flag_summary("baseline: pose confidence < 0.5", truth, base),
        "thresholds": list(model.thresholds),
        "detail": detail,
    }
    if out_json:
        out_json.write_text(json.dumps(result, indent=1, default=float))
        print("\nwrote", out_json)


def main(fig_dir: Path, model_path: Path, out_json: Path | None) -> None:
    if model_path.suffix == ".json":
        return main_flag(fig_dir, model_path, out_json)
    import joblib

    model = joblib.load(model_path)
    tm, te = model["thresholds"]
    rows = list(csv.DictReader((fig_dir / "manifest.csv").open()))
    truth, pred, base, detail = [], [], [], []
    for r in rows:
        truth.append(r["class"])
        info: dict = {"file": r["file"], "truth": r["class"]}
        try:
            frame = mv.to_frame(fig_dir / r["file"])
            try:
                kp = mv.pose(frame, URL)
            except ValueError:
                kp = None
            f = lc.features(frame, kp)
        except Exception as exc:  # noqa: BLE001 - report and carry on
            pred.append("error")
            base.append("error")
            info["error"] = str(exc)
            detail.append(info)
            continue
        if "_parts" not in f:
            pred.append("not_a_person")
            base.append("not_a_person")
            info["note"] = "no skeleton detected"
            detail.append(info)
            continue
        parts = sorted(f["_parts"])
        X = np.array([[f["_parts"][p][k] for k in model["part_features"]] for p in parts])
        pm = model["missing"].predict_proba(X)[:, 1]
        pe = model["extra"].predict_proba(X)[:, 1]
        m, e = pm.max() >= tm, pe.max() >= te
        pred.append(
            "missing_limb"
            if m and (not e or pm.max() / tm >= pe.max() / te)
            else "extra_limb"
            if e
            else "ok"
        )
        sc = min(f["_parts"][p]["score_min"] for p in ("l_arm", "r_arm", "l_leg", "r_leg"))
        base.append("missing_limb" if sc < 0.5 else "ok")
        info.update(
            pred=pred[-1],
            baseline=base[-1],
            min_limb_score=round(float(sc), 2),
            p_absent={p: round(float(v), 2) for p, v in zip(parts, pm, strict=True)},
            p_extra={p: round(float(v), 2) for p, v in zip(parts, pe, strict=True)},
        )
        detail.append(info)
    result = {
        "checker": report("trained per-limb checker", truth, pred),
        "baseline": report("baseline: pose confidence < 0.5 => missing_limb", truth, base),
        "thresholds": [tm, te],
        "detail": detail,
    }
    if out_json:
        out_json.write_text(json.dumps(result, indent=1, default=float))
        print("\nwrote", out_json)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) > 3 else None)
