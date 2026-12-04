"""Character mask, ported from Meta AnimatedDrawings ``examples/image_to_annotations.py::segment``.

Meta's segmentation is **classical image processing, not a neural network**: adaptive threshold,
morphology, border flood-fill, then keep the largest contour and fill its holes. We keep the
algorithm identical (so the mask Meta's mesh builder expects is what it gets) and only change the
failure mode: a ``SegmentationError`` instead of ``assert False``.

Original: Copyright (c) Meta Platforms, Inc. and affiliates, MIT license
(https://github.com/facebookresearch/AnimatedDrawings). ``tests/test_meta_segment.py`` checks this
port against Meta's own function when a checkout is available.
"""

from __future__ import annotations

import cv2
import numpy as np
from scipy import ndimage
from skimage import measure

from .errors import SegmentationError


def segment(img: np.ndarray) -> np.ndarray:
    """Return a uint8 mask (0/255), same HxW as ``img`` (HxWx3), of the largest drawn figure."""
    if img.ndim != 3:
        raise SegmentationError("Image must have 3 channels.", code="segmentation_failed")
    img = np.min(img, axis=2)
    img = cv2.adaptiveThreshold(img, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 115, 8)
    img = cv2.bitwise_not(img)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    img = cv2.morphologyEx(img, cv2.MORPH_CLOSE, kernel, iterations=2)
    img = cv2.morphologyEx(img, cv2.MORPH_DILATE, kernel, iterations=2)

    mask = np.zeros([img.shape[0] + 2, img.shape[1] + 2], np.uint8)
    mask[1:-1, 1:-1] = img.copy()
    im_floodfill = np.full(img.shape, 255, np.uint8)

    h, w = img.shape[:2]
    for x in range(0, w - 1, 10):
        cv2.floodFill(im_floodfill, mask, (x, 0), 0)
        cv2.floodFill(im_floodfill, mask, (x, h - 1), 0)
    for y in range(0, h - 1, 10):
        cv2.floodFill(im_floodfill, mask, (0, y), 0)
        cv2.floodFill(im_floodfill, mask, (w - 1, y), 0)

    im_floodfill[0, :] = 0
    im_floodfill[-1, :] = 0
    im_floodfill[:, 0] = 0
    im_floodfill[:, -1] = 0

    mask2 = cv2.bitwise_not(im_floodfill)
    best = None
    biggest = 0
    for c in measure.find_contours(mask2, 0.0):
        x = np.zeros(mask2.T.shape, np.uint8)
        cv2.fillPoly(x, [np.int32(c)], 1)
        size = len(np.where(x == 1)[0])
        if size > biggest:
            best = x
            biggest = size

    if best is None:
        raise SegmentationError(
            "We could not find a drawn character to cut out.", code="segmentation_failed"
        )
    best = ndimage.binary_fill_holes(best).astype(int)
    return (255 * best.astype(np.uint8)).T


# A mask that is (nearly) a filled rectangle, or covers most of the frame, is the sheet of paper (or
# a shadow), not a character. This happens when the frame still contains the paper's edge: Meta's
# flood fill starts at the frame border, so the edge turns the whole sheet into "the largest
# figure". Meta's detector crop avoids this; our manual frame has to be tight instead.
MAX_MASK_FRACTION = 0.60
RECT_FILL = 0.92
RECT_MIN_BBOX_FRACTION = 0.35


def mask_looks_like_background(mask: np.ndarray) -> bool:
    """True when ``mask`` is probably the page rather than a character (see comment above)."""
    on = mask > 0
    frac = float(on.mean())
    if frac >= MAX_MASK_FRACTION:
        return True
    if not on.any():
        return False
    ys, xs = np.nonzero(on)
    bbox_area = (xs.max() - xs.min() + 1) * (ys.max() - ys.min() + 1)
    return bbox_area / on.size >= RECT_MIN_BBOX_FRACTION and on.sum() / bbox_area >= RECT_FILL
