"""The limb check: "should the child take another look at this drawing?"

Pipeline position is the :class:`~doodlio.pipeline.validation.LimbValidator` hook (after the
skeleton, before the mesh). It does not say *what* looks wrong and it never marks a joint absent
or blocks anything: it only sets ``needs_review`` so the UI can ask the child to look again, and
the child can carry on regardless. Measured behaviour and limits (small test, one drawer) are in
``docs/limb_checker_results.md``.

The model is a small random forest exported as JSON (``backend/doodlio/assets/limb_checker.json``,
see ``scripts/export_limb_model.py``) and evaluated with numpy only.
"""

from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np

from .limb_features import FRAME, part_features
from .limb_model import BUNDLED_MODEL_NAME, LimbModel
from .settings import Settings
from .validation import LimbValidator, PassthroughValidator, ValidationContext, ValidationReport

log = logging.getLogger(__name__)
BUNDLED_MODEL = Path(__file__).resolve().parent.parent / "assets" / BUNDLED_MODEL_NAME


class PoseInkValidator:
    name = "pose-ink-forest"

    def __init__(self, model: LimbModel):
        self.model = model

    def _skipped(self, why: str) -> ValidationReport:
        return ValidationReport(self.name, validated=False, notes=[f"Limb check skipped: {why}."])

    def validate(self, ctx: ValidationContext) -> ValidationReport:
        if ctx.keypoints is None:
            return self._skipped("the pose model gave no confidences")
        try:
            frame, mask, kp = _standard_frame(ctx)
            flagged, pm, pe = self.model.needs_review(part_features(frame, kp, mask > 0))
        except Exception as exc:  # noqa: BLE001 - a check must never break the pipeline
            log.warning("limb check failed: %s", exc)
            return self._skipped("it could not read this drawing")
        return ValidationReport(
            self.name,
            validated=True,
            needs_review=bool(flagged),
            notes=["Please take another look at the drawing."] if flagged else [],
            details={
                "p_missing": round(pm, 3),
                "p_extra": round(pe, 3),
                "thresholds": list(self.model.thresholds),
            },
        )


def _standard_frame(ctx: ValidationContext) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The feature code is tuned for a 1000 px frame; rescale other sizes."""
    image, mask, kp = ctx.image_rgb, ctx.mask, np.asarray(ctx.keypoints, dtype=np.float64)
    n = image.shape[0]
    if n != FRAME:
        image = cv2.resize(image, (FRAME, FRAME), interpolation=cv2.INTER_AREA)
        mask = cv2.resize(mask, (FRAME, FRAME), interpolation=cv2.INTER_NEAREST)
        kp = kp.copy()
        kp[:, :2] *= FRAME / n
    return image, mask, kp


def build_validator(settings: Settings) -> LimbValidator:
    """The bundled model unless ``DOODLIO_LIMB_MODEL`` says ``off`` or names another file."""
    choice = settings.limb_model.strip()
    if choice.lower() == "off":
        return PassthroughValidator()
    path = Path(choice) if choice else BUNDLED_MODEL
    try:
        return PoseInkValidator(LimbModel.load(path))
    except (OSError, ValueError, KeyError) as exc:
        log.warning("limb check is off: could not load %s (%s)", path, exc)
        return PassthroughValidator()
