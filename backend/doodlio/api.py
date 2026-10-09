"""FastAPI app: web UI plus the drawing-check API (uploads stay in memory)."""

from __future__ import annotations

import base64
import io
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError

from . import templates
from .limbcheck import analyze
from .segment import cutout, segment, to_rgb

MAX_BYTES = 8 * 1024 * 1024
MAX_SIDE = 1600
WEB_DIR = Path(__file__).resolve().parents[2] / "web"

app = FastAPI(title="Doodlio", docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/templates")
def list_templates():
    return templates.listing()


@app.get("/api/templates/{name}.png")
def template_png(name: str):
    if name not in templates.TEMPLATES:
        raise HTTPException(404, "unknown template")
    return Response(
        templates.png(name),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@app.post("/api/analyze")
async def analyze_drawing(file: UploadFile = File(...)):  # noqa: B008
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Image is larger than 8 MB")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, "That file is not an image we can read") from exc
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    report = analyze(img)
    out = report.to_dict()
    out["cutout"] = None
    if report.accepted:
        rgb = to_rgb(img)
        rgba = cutout(rgb, segment(rgb))
        buf = io.BytesIO()
        Image.fromarray(rgba).save(buf, "PNG")
        out["cutout"] = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    if not report.accepted:
        out["templates"] = templates.listing()
    return out


if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
