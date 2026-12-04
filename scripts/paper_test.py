"""Cut the team's paper test pages (CamScanner PDFs of notebook pages) into one image per figure.

    python scripts/paper_test.py PDF_DIR OUT_DIR   # PDF_DIR: okay.pdf, missing.pdf, extra_limbs.pdf

Each page holds many small figures on ruled paper, so the boxes below were placed by hand (in
the coordinates of a 0.42x preview of the extracted page image, identified by the page's pixel
size). The ruled lines are painted out so they do not count as part of the drawing.

Writes ``OUT_DIR/<class>_<page>_<k>.png`` (class: ok, missing_limb, extra_limb) and
``manifest.csv``. All figures come from one drawer: report them as ONE source group.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

SCALE = 0.42  # the boxes below are in this preview's coordinates
# page pixel size -> (class, page id, boxes x0,y0,x1,y1)
PAGES = {
    (1696, 2856): (
        "ok",
        "p1",
        [
            (85, 115, 160, 255),
            (270, 65, 400, 230),
            (505, 75, 625, 205),
            (75, 315, 160, 460),
            (270, 295, 385, 445),
            (500, 295, 615, 445),
            (60, 495, 150, 665),
            (290, 495, 400, 665),
            (495, 500, 640, 660),
            (55, 735, 135, 840),
            (290, 730, 375, 830),
            (465, 725, 655, 880),
            (30, 915, 150, 1060),
            (240, 945, 390, 1065),
            (525, 960, 610, 1020),
        ],
    ),
    (2220, 1672): (
        "ok",
        "p2",
        [
            (40, 185, 135, 355),
            (335, 205, 530, 365),
            (735, 205, 855, 395),
            (20, 465, 110, 595),
            (400, 460, 500, 615),
            (735, 485, 865, 595),
        ],
    ),
    (2092, 2740): (
        "missing_limb",
        "p3",
        [
            (20, 85, 115, 235),
            (385, 90, 450, 170),
            (710, 100, 795, 250),
            (25, 335, 115, 490),
            (375, 330, 465, 495),
            (685, 370, 800, 460),
            (20, 575, 100, 755),
            (355, 575, 480, 710),
            (730, 590, 785, 700),
            (15, 845, 70, 935),
            (340, 805, 540, 980),
            (660, 815, 810, 975),
        ],
    ),
    (2316, 2448): (
        "missing_limb",
        "p4",
        [
            (130, 205, 215, 340),
            (485, 190, 600, 290),
            (790, 170, 840, 300),
            (120, 465, 185, 585),
            (415, 395, 615, 540),
            (760, 390, 870, 575),
            (115, 665, 190, 720),
            (470, 630, 545, 745),
            (780, 630, 845, 745),
            (75, 800, 205, 945),
        ],
    ),
    (2068, 1508): (
        "extra_limb",
        "p1",
        [
            (95, 160, 175, 325),
            (410, 170, 620, 285),
            (700, 170, 850, 395),
            (80, 405, 200, 505),
            (425, 385, 525, 505),
            (705, 430, 830, 565),
        ],
    ),
    (2116, 3312): (
        "extra_limb",
        "p2",
        [
            (35, 125, 195, 335),
            (360, 105, 475, 275),
            (645, 120, 805, 225),
            (15, 400, 155, 590),
            (295, 400, 515, 615),
            (655, 420, 840, 545),
            (10, 750, 200, 910),
            (335, 735, 475, 905),
            (705, 740, 785, 895),
            (35, 1070, 135, 1140),
        ],
    ),
}


def page_images(pdf: Path) -> list[Image.Image]:
    """The big embedded JPEGs of a scanner PDF, in file order (no poppler needed)."""
    data = pdf.read_bytes()
    out = []
    for m in re.finditer(rb"stream\r?\n", data):
        start = m.end()
        if data[start : start + 2] != b"\xff\xd8":
            continue
        end = data.find(b"endstream", start)
        try:
            im = Image.open(io.BytesIO(data[start:end])).convert("RGB")
        except Exception:  # noqa: BLE001 - not an image stream
            continue
        if min(im.size) > 800:
            out.append(im)
    return out


def remove_ruled_lines(rgb: np.ndarray) -> np.ndarray:
    """Paint out the long, nearly horizontal ruled lines; keep the short strokes of the figure."""
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    ink = (gray.astype(np.int16) < cv2.blur(gray, (41, 41)).astype(np.int16) - 12).astype(np.uint8)
    lines = np.zeros_like(ink)
    length = max(int(w * 0.55), 15)
    for ang in (-5, -2.5, 0, 2.5, 5):
        k = np.zeros((length, length), np.uint8)
        cv2.line(k, (0, length // 2), (length - 1, length // 2), 1, 1)
        m = cv2.getRotationMatrix2D((length / 2, length / 2), ang, 1)
        k = cv2.warpAffine(k, m, (length, length), flags=cv2.INTER_NEAREST)
        lines |= cv2.morphologyEx(ink, cv2.MORPH_OPEN, k)
    lines = cv2.dilate(lines, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (1, 5)) + 0)
    lines = cv2.dilate(lines, np.ones((3, 3), np.uint8))
    return cv2.inpaint(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), lines, 3, cv2.INPAINT_TELEA)[..., ::-1]


def cut(pdf_dir: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    rows = []
    for pdf in sorted(pdf_dir.glob("*.pdf")):
        for im in page_images(pdf):
            digest = hashlib.md5(im.tobytes()).hexdigest()
            if digest in seen or im.size not in PAGES:  # the same scan can appear in two PDFs
                continue
            seen.add(digest)
            cls, page, boxes = PAGES[im.size]
            arr = np.asarray(im)
            for k, (x0, y0, x1, y1) in enumerate(boxes, 1):
                x0, y0, x1, y1 = (int(v / SCALE) for v in (x0, y0, x1, y1))
                pad = int(0.12 * max(x1 - x0, y1 - y0)) + 12
                crop = arr[max(y0 - pad, 0) : y1 + pad, max(x0 - pad, 0) : x1 + pad]
                name = f"{cls}_{page}_{k:02d}.png"
                Image.fromarray(np.ascontiguousarray(remove_ruled_lines(crop))).save(out / name)
                rows.append(
                    {
                        "file": name,
                        "class": cls,
                        "page": f"{cls}_{page}",
                        "drawer": "A",
                        "source_pdf": pdf.name,
                    }
                )
    with open(out / "manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["file", "class", "page", "drawer", "source_pdf"])
        w.writeheader()
        w.writerows(rows)
    print(
        len(rows),
        "figures written;",
        {c: sum(r["class"] == c for r in rows) for c in ("ok", "missing_limb", "extra_limb")},
    )


if __name__ == "__main__":
    cut(Path(sys.argv[1]), Path(sys.argv[2]))
