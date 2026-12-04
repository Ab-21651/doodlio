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
from .api_v2 import error_response
from .api_v2 import router as v2_router
from .limbcheck import analyze
from .pipeline.errors import PipelineError
from .segment import cutout, cutout_box, segment, to_rgb

MAX_BYTES = 8 * 1024 * 1024
MAX_SIDE = 1600
WEB_DIR = Path(__file__).resolve().parents[2] / "web"

app = FastAPI(title="Doodlio", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(v2_router)


@app.exception_handler(PipelineError)
async def pipeline_error_handler(_request, exc: PipelineError):
    return error_response(exc)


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


@app.post("/api/analyze", deprecated=True)
async def analyze_drawing(file: UploadFile = File(...)):  # noqa: B008
    """DEPRECATED evaluation baseline (classical limb counter). The product flow is /api/v2."""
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
        seg = segment(rgb)
        rgba = cutout(rgb, seg)
        cx0, cy0, cx1, cy1 = cutout_box(rgb.shape, seg.bbox)
        bx0, by0, bx1, by1 = seg.bbox
        out["tips"] = [
            [
                (bx0 + fx * (bx1 - bx0) - cx0) / (cx1 - cx0),
                (by0 + fy * (by1 - by0) - cy0) / (cy1 - cy0),
            ]
            for fx, fy in report.tips
        ]
        buf = io.BytesIO()
        Image.fromarray(rgba).save(buf, "PNG")
        out["cutout"] = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    if not report.accepted:
        out["templates"] = templates.listing()
    return out


class RevalidatingStaticFiles(StaticFiles):
    """Static files that the browser must re-check on every load (cheap: the ETag answers 304).

    Without a Cache-Control header browsers cache pages heuristically, so after an update a stale
    index.html could be shown next to a new stylesheet.
    """

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


if WEB_DIR.is_dir():
    app.mount("/", RevalidatingStaticFiles(directory=WEB_DIR, html=True), name="web")
