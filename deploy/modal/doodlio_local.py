"""Doodlio on your laptop, with Modal only for the heavy steps (SPLIT mode).

Everything the child sees runs here: upload, framing, segmentation, the limb check, the joint editor.
Two steps go to Modal, and only when the child reaches them:
  * skeleton step  -> the GPU pose model  (``Pose`` in modal_app.py; wakes a T4/L4/A10, sleeps after 7 idle min)
  * mesh step      -> Meta's mesh builder (``mesh`` in modal_app.py; CPU only, cheap)
The drawing never leaves the laptop before the skeleton step. Requests carry the Modal proxy-auth token,
the only thing that can wake a container; without it Modal answers 401 and nothing boots.

Run:  python deploy/modal/doodlio_local.py     then open http://127.0.0.1:8000
Needs ~/.config/doodlio-modal.env with DOODLIO_POSE_URL, DOODLIO_MESH_URL, MODAL_KEY, MODAL_SECRET.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
import uvicorn  # noqa: E402

from doodlio.api import app  # noqa: E402
from doodlio.api_v2 import get_service  # noqa: E402
from doodlio.pipeline.mesh import Mesh, MeshFailed  # noqa: E402
from doodlio.pipeline.pose import TorchServePoseEstimator  # noqa: E402
from doodlio.pipeline.pose_ink_validator import build_validator  # noqa: E402
from doodlio.pipeline.service import PipelineService  # noqa: E402
from doodlio.pipeline.settings import Settings  # noqa: E402

ENV = os.path.expanduser("~/.config/doodlio-modal.env")
cfg = dict(line.strip().split("=", 1) for line in open(ENV) if "=" in line)
POSE_URL, MESH_URL = cfg["DOODLIO_POSE_URL"].rstrip("/"), cfg["DOODLIO_MESH_URL"].rstrip("/")
AUTH = {"Modal-Key": cfg["MODAL_KEY"], "Modal-Secret": cfg["MODAL_SECRET"]}
PORT = int(os.environ.get("PORT", "8000"))
POSE_PORT = int(os.environ.get("DOODLIO_POSE_PROXY_PORT", "8080"))
WAKE_S = 330.0  # how long one request may wait for a cold start (TorchServe boot + GPU queue)

HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "accept-encoding",
    "content-encoding",
}


def _log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---- local proxy: looks like TorchServe on 127.0.0.1:8080, forwards to the Modal Pose endpoint ----
_pose_client = httpx.Client(timeout=httpx.Timeout(WAKE_S, connect=30.0), follow_redirects=True)


class PoseProxy(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _go(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        headers.update(AUTH)
        if self.path.startswith("/predictions/"):
            _log(
                "skeleton step: sending the framed drawing to the pose model on Modal "
                "(a cold start can take a few minutes) ..."
            )
        t0 = time.time()
        try:
            r = _pose_client.request(
                self.command, POSE_URL + self.path, headers=headers, content=body
            )
        except httpx.TransportError as e:
            self.send_error(503, f"Modal pose service did not answer: {e.__class__.__name__}")
            return
        if self.path.startswith("/predictions/"):
            _log(f"pose model answered HTTP {r.status_code} in {time.time() - t0:.1f}s")
        out = r.content
        self.send_response(r.status_code)
        for k, v in r.headers.items():
            if k.lower() not in HOP:
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = do_HEAD = _go

    def log_message(self, *a):
        pass


# ---- remote mesher: posts the bundle to the Modal mesh endpoint, gets mesh.json back ------------
class ModalMesher:
    def __init__(self):
        self.client = httpx.Client(timeout=httpx.Timeout(WAKE_S, connect=30.0), headers=AUTH)

    def status(self) -> dict:
        return {"available": True, "problems": [], "motions": ["dab"], "where": MESH_URL}

    def build(self, bundle_dir: Path, out_json: Path) -> Mesh:
        _log("mesh step: sending the character bundle to Meta's mesh builder on Modal ...")
        t0 = time.time()
        files = {
            "char_cfg": (
                "char_cfg.yaml",
                (bundle_dir / "char_cfg.yaml").read_bytes(),
                "application/x-yaml",
            ),
            "texture": ("texture.png", (bundle_dir / "texture.png").read_bytes(), "image/png"),
            "mask": ("mask.png", (bundle_dir / "mask.png").read_bytes(), "image/png"),
        }
        try:
            r = self.client.post(MESH_URL + "/mesh", files=files)
        except httpx.TransportError as e:
            raise MeshFailed(
                f"Modal mesh service did not answer: {e.__class__.__name__}",
                code="mesher_unavailable",
            ) from e
        _log(f"mesh builder answered HTTP {r.status_code} in {time.time() - t0:.1f}s")
        if r.status_code == 401:
            raise MeshFailed("Modal rejected the proxy token (401).", code="mesher_unavailable")
        if r.status_code >= 300:
            detail = ""
            try:
                detail = r.json().get("detail", {}).get("message", "") or r.text[:300]
            except ValueError:
                detail = r.text[:300]
            raise MeshFailed(f"Meta's mesh builder failed on Modal: {detail}")
        out_json.write_text(r.text)
        return Mesh.from_json(json.loads(r.text))


def main() -> None:
    settings = Settings.from_env()
    local_pose = f"http://127.0.0.1:{POSE_PORT}"
    pose = TorchServePoseEstimator(local_pose, local_pose, settings.pose_model, WAKE_S, False)
    svc = PipelineService(settings, pose, validator=build_validator(settings), mesher=ModalMesher())
    app.dependency_overrides[get_service] = lambda: svc

    proxy = ThreadingHTTPServer(("127.0.0.1", POSE_PORT), PoseProxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    print(
        f"Doodlio (local) on http://127.0.0.1:{PORT}\n"
        f"  pose  -> {POSE_URL}  (via 127.0.0.1:{POSE_PORT})\n"
        f"  mesh  -> {MESH_URL}\n"
        "Modal is contacted only at the skeleton and mesh steps; containers sleep after 7 idle minutes.",
        flush=True,
    )
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
