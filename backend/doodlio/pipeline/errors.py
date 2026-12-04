"""Errors that carry an HTTP status and a stable machine-readable code for the UI."""

from __future__ import annotations


class PipelineError(Exception):
    status = 400
    code = "error"

    def __init__(self, message: str, *, code: str | None = None, status: int | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status:
            self.status = status

    def to_detail(self) -> dict:
        return {"code": self.code, "message": self.message}


class InputError(PipelineError):
    """The uploaded/drawn image cannot be used."""

    code = "bad_input"


class FrameError(PipelineError):
    code = "bad_frame"
    status = 422


class SegmentationError(PipelineError):
    code = "segmentation_failed"
    status = 422


class SkeletonError(PipelineError):
    code = "bad_skeleton"
    status = 422


class NotReadyError(PipelineError):
    """A stage was requested before its prerequisites exist."""

    code = "not_ready"
    status = 409


class NotFoundError(PipelineError):
    code = "not_found"
    status = 404
