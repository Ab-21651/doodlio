"""Client for Meta's pretrained ``drawn_humanoid_pose_estimator`` served by TorchServe.

Meta calls it as ``POST /predictions/drawn_humanoid_pose_estimator`` with the (cropped) character
image as multipart field ``data`` and expects a JSON list with one entry per skeleton found,
each holding ``keypoints`` (17 COCO joints; columns x, y and, we expect, a score).

Drawings are only ever sent to the configured TorchServe URL, which must be a loopback address
unless ``allow_remote`` is set explicitly (nothing leaves the machine by default).
"""

from __future__ import annotations

import ipaddress
import json
import socket
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlparse

import httpx
import numpy as np

from .errors import PipelineError
from .skeleton import N_COCO


class PoseServiceError(PipelineError):
    code = "pose_service_error"
    status = 502


class PoseServiceUnavailable(PoseServiceError):
    code = "pose_service_unavailable"
    status = 503


class PoseModelMissing(PoseServiceError):
    code = "pose_model_missing"
    status = 503


class PoseResponseError(PoseServiceError):
    code = "pose_bad_response"
    status = 502


class NoSkeletonDetected(PoseServiceError):
    code = "no_skeleton"
    status = 422


class MultipleSkeletons(PoseServiceError):
    code = "multiple_skeletons"
    status = 422


@dataclass
class PoseResult:
    keypoints: np.ndarray  # 17x2, pixels of the image that was sent
    scores: np.ndarray | None  # 17 values or None when the model gave only x, y


class PoseEstimator(Protocol):
    """Anything that turns a PNG of a framed character into 17 COCO keypoints."""

    name: str

    def estimate(self, png: bytes) -> PoseResult: ...

    def health(self) -> dict: ...


def _is_loopback(host: str) -> bool:
    if host in {"localhost", "ip6-localhost"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        try:
            return all(
                ipaddress.ip_address(info[4][0]).is_loopback
                for info in socket.getaddrinfo(host, None)
            )
        except OSError:
            return False


def parse_pose_response(payload: object) -> PoseResult:
    """Validate TorchServe's JSON and return the single skeleton, mirroring Meta's checks."""
    if isinstance(payload, dict) and payload.get("code") == 404:
        raise PoseModelMissing(
            "The pose model is not loaded. Check that drawn_humanoid_pose_estimator.mar is in the "
            "TorchServe model store."
        )
    if not isinstance(payload, list):
        raise PoseResponseError("The pose service returned an unexpected response.")
    if len(payload) == 0:
        raise NoSkeletonDetected(
            "We could not find a body in the frame. Make the drawing bigger and fit the whole "
            "character inside the box."
        )
    if len(payload) > 1:
        raise MultipleSkeletons(
            f"We found {len(payload)} figures in the frame. Please frame one character at a time."
        )
    try:
        arr = np.asarray(payload[0]["keypoints"], dtype=float)
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise PoseResponseError("The pose service result has no usable keypoints.") from exc
    if arr.ndim != 2 or arr.shape[0] != N_COCO or arr.shape[1] not in (2, 3):
        raise PoseResponseError(
            f"Expected {N_COCO} keypoints (x, y[, score]); got shape {tuple(arr.shape)}."
        )
    if not np.isfinite(arr).all():
        raise PoseResponseError("The pose service returned non-finite keypoints.")
    scores = arr[:, 2] if arr.shape[1] == 3 else None
    return PoseResult(arr[:, :2], scores)


class TorchServePoseEstimator:
    name = "torchserve"

    def __init__(
        self,
        base_url: str,
        management_url: str,
        model: str,
        timeout: float = 60.0,
        allow_remote: bool = False,
    ):
        for url in (base_url, management_url):
            host = urlparse(url).hostname or ""
            if not allow_remote and not _is_loopback(host):
                raise ValueError(
                    f"Refusing to send drawings to non-local host {host!r}. Set "
                    "DOODLIO_ALLOW_REMOTE_POSE=1 only if you really mean it."
                )
        self.base_url, self.management_url = base_url.rstrip("/"), management_url.rstrip("/")
        self.model, self.timeout = model, timeout

    def estimate(self, png: bytes) -> PoseResult:
        url = f"{self.base_url}/predictions/{self.model}"
        try:
            r = httpx.post(
                url, files={"data": ("drawing.png", png, "image/png")}, timeout=self.timeout
            )
        except httpx.TimeoutException as exc:
            raise PoseServiceUnavailable("The pose service took too long to answer.") from exc
        except httpx.TransportError as exc:
            raise PoseServiceUnavailable(
                "The pose service is not running. Start TorchServe (see README) and try again."
            ) from exc
        try:
            body = r.json()
        except (json.JSONDecodeError, ValueError):
            body = None
        if r.status_code == 404 or (isinstance(body, dict) and body.get("code") == 404):
            raise PoseModelMissing(
                "The pose model is not loaded. Check that drawn_humanoid_pose_estimator.mar is in "
                "the TorchServe model store."
            )
        if r.status_code >= 300:
            raise PoseServiceError(f"The pose service failed (HTTP {r.status_code}).")
        if body is None:
            raise PoseResponseError("The pose service did not return JSON.")
        return parse_pose_response(body)

    def health(self) -> dict:
        out: dict = {"estimator": self.name, "reachable": False, "model_loaded": None, "detail": ""}
        try:
            r = httpx.get(f"{self.base_url}/ping", timeout=3.0)
            out["reachable"] = r.status_code == 200
            out["detail"] = r.text.strip()[:200]
        except httpx.HTTPError as exc:
            out["detail"] = f"unreachable: {type(exc).__name__}"
            return out
        try:
            r = httpx.get(f"{self.management_url}/models", timeout=3.0)
            names = [m.get("modelName") for m in r.json().get("models", [])]
            out["model_loaded"] = self.model in names
        except (httpx.HTTPError, ValueError, AttributeError):
            out["model_loaded"] = None  # management API not reachable: unknown
        return out
