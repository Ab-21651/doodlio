"""``/api/v2``: the Meta AnimatedDrawings pipeline (replaces the limb gate in ``/api/analyze``)."""

from __future__ import annotations

from functools import lru_cache

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .pipeline.errors import PipelineError
from .pipeline.framing import FrameTransform
from .pipeline.pose import TorchServePoseEstimator
from .pipeline.pose_ink_validator import build_validator
from .pipeline.service import PipelineService
from .pipeline.settings import Settings

router = APIRouter(prefix="/api/v2")


@lru_cache(maxsize=1)
def get_service() -> PipelineService:
    """Process-wide service. Tests replace it with ``app.dependency_overrides``."""
    s = Settings.from_env()
    pose = TorchServePoseEstimator(
        s.torchserve_url,
        s.torchserve_management_url,
        s.pose_model,
        s.pose_timeout_s,
        s.allow_remote_pose,
    )
    return PipelineService(s, pose, validator=build_validator(s))


class FrameBody(BaseModel):
    scale: float = Field(gt=0)
    tx: float
    ty: float


class SkeletonBody(BaseModel):
    moves: dict[str, list[float]] = {}
    confirm_all: bool = False


class AnimateBody(BaseModel):
    motion: str = "dab"


def error_response(exc: PipelineError) -> JSONResponse:
    return JSONResponse({"detail": exc.to_detail()}, status_code=exc.status)


@router.get("/health")
def health(svc: PipelineService = Depends(get_service)):  # noqa: B008
    return {"status": "ok", **svc.health()}


@router.get("/motions")
def motions(svc: PipelineService = Depends(get_service)):  # noqa: B008
    return {"motions": svc.runner.motions()}


@router.post("/sessions")
async def create_session(
    file: UploadFile = File(...),  # noqa: B008
    svc: PipelineService = Depends(get_service),  # noqa: B008
):
    data = await file.read(svc.settings.max_upload_bytes + 1)
    return svc.create_session(data)


@router.put("/sessions/{sid}/frame")
def set_frame(sid: str, body: FrameBody, svc: PipelineService = Depends(get_service)):  # noqa: B008
    return svc.set_frame(sid, FrameTransform(body.scale, body.tx, body.ty))


@router.post("/sessions/{sid}/process")
def process(sid: str, svc: PipelineService = Depends(get_service)):  # noqa: B008
    return svc.process(sid)


@router.get("/sessions/{sid}/skeleton")
def get_skeleton(sid: str, svc: PipelineService = Depends(get_service)):  # noqa: B008
    return svc.skeleton_state(sid)


@router.put("/sessions/{sid}/skeleton")
def put_skeleton(
    sid: str,
    body: SkeletonBody,
    svc: PipelineService = Depends(get_service),  # noqa: B008
):
    return svc.update_skeleton(sid, body.moves, body.confirm_all)


@router.post("/sessions/{sid}/mesh", status_code=202)
def mesh(sid: str, svc: PipelineService = Depends(get_service)):  # noqa: B008
    """Meta's mesh bound to the skeleton, drawn over the body. No animation."""
    return svc.start_mesh(sid)


@router.get("/sessions/{sid}/mesh")
def mesh_state(sid: str, svc: PipelineService = Depends(get_service)):  # noqa: B008
    return svc.mesh_state(sid)


@router.post("/sessions/{sid}/animate", status_code=202)
def animate(
    sid: str,
    body: AnimateBody,
    svc: PipelineService = Depends(get_service),  # noqa: B008
):
    return svc.start_animation(sid, body.motion)


@router.get("/sessions/{sid}/animation")
def animation(sid: str, svc: PipelineService = Depends(get_service)):  # noqa: B008
    return svc.animation_state(sid)


@router.get("/sessions/{sid}/files/{name}")
def get_file(sid: str, name: str, svc: PipelineService = Depends(get_service)):  # noqa: B008
    p = svc.file_path(sid, name)
    media = {"gif": "image/gif", "json": "application/json"}.get(
        name.rsplit(".", 1)[-1], "image/png"
    )
    return FileResponse(p, media_type=media, headers={"Cache-Control": "no-store"})


@router.delete("/sessions/{sid}", status_code=204)
def delete_session(sid: str, svc: PipelineService = Depends(get_service)):  # noqa: B008
    svc.delete(sid)
