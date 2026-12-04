"""Doodlio on Modal: the GPU pose model, the Meta mesh stage, and (optionally) the whole web app.

Two ways to use it:
  * SPLIT (recommended, cheapest): the web app runs on your laptop (deploy/modal/doodlio_local.py) and
    calls Modal only at the skeleton step (``Pose``, GPU) and the mesh step (``mesh``, CPU only).
    The drawing stays on the laptop for upload, framing, segmentation and the limb check.
  * ALL-IN-ONE: ``Doodlio`` serves the whole app from one GPU container (deploy/modal/doodlio_modal.py).

COST SAFETY (read before changing anything):
  * GPU order is cheapest first: T4, then L4, then A10. Modal takes the first type with free capacity,
    so a shortage of one type (what happened with L4) no longer blocks the wake.
  * One container at most per function (max_containers=1). Scales to zero after 7 idle minutes.
    min_containers=0, no buffer, no schedules, no cron, no retries, no background wakers.
  * Every web endpoint requires Modal proxy-auth tokens: strangers are rejected at Modal's edge BEFORE
    any container starts. Only requests carrying Modal-Key/Modal-Secret can wake anything.
  * Hard stop: after MAX_UPTIME_S a container stops taking new inputs and exits.
    startup_timeout / timeout bound a stuck boot or request.
Kill switch:  modal app stop doodlio

Deploy:  DOODLIO_SRC=<folder containing backend/ and web/>  modal deploy modal_app.py
"""

import json
import os
import pathlib
import subprocess
import time
import urllib.request

import modal

APP_NAME = "doodlio"
GPU = ["T4", "L4", "A10"]  # cheapest first; Modal uses the first one with free capacity
IDLE_SECONDS = 420  # 7 minutes
MAX_UPTIME_S = 2 * 60 * 60  # hard cap per container life
AD_COMMIT = "b859684"  # Meta AnimatedDrawings (archived) pinned
MAR_URL = "https://github.com/facebookresearch/AnimatedDrawings/releases/download/v0.0.1/drawn_humanoid_pose_estimator.mar"

SRC = pathlib.Path(
    os.environ.get("DOODLIO_SRC", pathlib.Path(__file__).parent / "src")
)  # has backend/ and web/

TORCH = "torch==1.13.1+cu117 torchvision==0.14.1+cu117"
MMCV_LINKS = "https://download.openmmlab.com/mmcv/dist/cu117/torch1.13.0/index.html"

image = (
    modal.Image.from_registry("python:3.11-slim-bookworm")
    .apt_install(
        "git",
        "curl",
        "ca-certificates",
        "build-essential",
        "openjdk-17-jre-headless",
        "libgl1",
        "libglib2.0-0",
        "libegl1",
        "libsm6",
        "libxext6",
        "libxrender1",
    )
    .pip_install("uv")
    .run_commands(
        # --- pose env (Meta's TorchServe model: torch + mmcv-full + mmdet + mmpose), CUDA 11.7 ---
        "uv venv /opt/pose --python 3.8",
        "uv pip install --python /opt/pose/bin/python numpy==1.24.4 cython setuptools wheel",
        f"uv pip install --python /opt/pose/bin/python --index-strategy unsafe-best-match "
        f"--extra-index-url https://download.pytorch.org/whl/cu117 {TORCH}",
        f"uv pip install --python /opt/pose/bin/python mmcv-full==1.7.0 -f {MMCV_LINKS}",
        "uv pip install --python /opt/pose/bin/python --no-build-isolation xtcocotools",
        "uv pip install --python /opt/pose/bin/python pip 'setuptools<70' wheel",
        "uv pip install --python /opt/pose/bin/python --no-build-isolation chumpy",
        "uv pip install --python /opt/pose/bin/python mmdet==2.27.0 mmpose==0.29.0 "
        "torchserve==0.8.2 torch-model-archiver==0.8.2 nvgpu",
        # --- Meta AnimatedDrawings env (mesh + binding) ---
        "uv venv /opt/ad --python 3.10",
        f"git clone https://github.com/facebookresearch/AnimatedDrawings /opt/AnimatedDrawings "
        f"&& cd /opt/AnimatedDrawings && git checkout {AD_COMMIT}",
        "uv pip install --python /opt/ad/bin/python -e /opt/AnimatedDrawings",
        # --- pose model weights (public Meta release) ---
        f"mkdir -p /models && curl -sSL -o /models/drawn_humanoid_pose_estimator.mar {MAR_URL}",
    )
    .run_commands(
        "uv pip install --python /opt/ad/bin/python 'setuptools<70' wheel"
    )  # Meta's code imports pkg_resources
    # --- Doodlio application (python 3.11 base) ---
    .pip_install(
        "numpy>=1.26",
        "pillow>=10.3",
        "scipy>=1.11",
        "scikit-image>=0.22",
        "opencv-python-headless>=4.9",
        "fastapi>=0.110",
        "uvicorn[standard]>=0.29",
        "python-multipart>=0.0.9",
        "httpx>=0.27",
        "pyyaml>=6",
    )
    .env(
        {
            "PYTHONPATH": "/srv/doodlio/backend",
            "DOODLIO_TORCHSERVE_URL": "http://127.0.0.1:8080",
            "DOODLIO_AD_ROOT": "/opt/AnimatedDrawings",
            "DOODLIO_AD_PYTHON": "/opt/ad/bin/python",
            "DOODLIO_DATA_DIR": "/tmp/doodlio-data",
        }
    )
    .add_local_dir(
        SRC / "backend" / "doodlio",
        "/srv/doodlio/backend/doodlio",
        ignore=["**/__pycache__", "**/*.pyc"],
    )
    .add_local_dir(SRC / "web", "/srv/doodlio/web")
)

app = modal.App(APP_NAME, image=image)

TS_CONFIG = """inference_address=http://127.0.0.1:8080
management_address=http://127.0.0.1:8081
metrics_address=http://127.0.0.1:8082
model_store=/models
load_models=drawn_humanoid_pose_estimator.mar
default_workers_per_model=1
number_of_gpu=1
"""
TS_URL, TS_MGMT = "http://127.0.0.1:8080", "http://127.0.0.1:8081"
GPU_OPTS = dict(
    gpu=GPU,
    scaledown_window=IDLE_SECONDS,  # idle -> container exits after 7 min without requests
    min_containers=0,  # never keep anything warm
    max_containers=1,  # never more than one GPU container
    timeout=600,  # max seconds for any single request
    startup_timeout=420,  # a stuck boot is killed, not billed forever
    # no retries=, no schedule=: nothing can restart or wake this on its own
)


def _get(url, timeout=3):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode()


def _start_torchserve():
    """Start Meta's pose model under TorchServe and wait until its worker is READY (no retry loop)."""
    os.makedirs("/tmp/ts", exist_ok=True)
    with open("/tmp/ts/config.properties", "w") as f:
        f.write(TS_CONFIG)
    env = dict(os.environ, PATH="/opt/pose/bin:" + os.environ["PATH"])
    ts = subprocess.Popen(
        [
            "/opt/pose/bin/torchserve",
            "--start",
            "--foreground",
            "--ncs",
            "--model-store",
            "/models",
            "--ts-config",
            "/tmp/ts/config.properties",
        ],
        env=env,
        stdout=open("/tmp/ts/out.log", "w"),
        stderr=subprocess.STDOUT,
    )
    deadline = time.time() + 300
    while time.time() < deadline and ts.poll() is None:
        try:
            info = json.loads(_get(f"{TS_MGMT}/models/drawn_humanoid_pose_estimator"))
            workers = info[0].get("workers", [])
            if workers and all(w.get("status") == "READY" for w in workers):
                return ts
        except Exception:
            pass
        time.sleep(2)
    tail = open("/tmp/ts/out.log").read()[-1500:]
    raise RuntimeError(
        "TorchServe did not become ready; stopping container (no retry loop).\n" + tail
    )


def _stop(proc):
    try:
        proc.terminate()
    except Exception:
        pass


# ---------------------------------------------------------------------------------------------
# SPLIT mode, part 1: the pose model only (GPU). Same HTTP shape as TorchServe, so the laptop's
# unchanged pose client talks to it through a small local proxy that adds the proxy-auth headers.
# ---------------------------------------------------------------------------------------------
@app.cls(**GPU_OPTS)
@modal.concurrent(max_inputs=8)
class Pose:
    @modal.enter()
    def start(self):
        self.t0 = time.time()
        self.ts = _start_torchserve()

    @modal.exit()
    def stop(self):
        _stop(self.ts)

    @modal.asgi_app(requires_proxy_auth=True)
    def pose(self):
        import httpx
        from fastapi import FastAPI, Request, Response

        api = FastAPI(title="Doodlio pose (TorchServe passthrough)")
        client = httpx.AsyncClient(timeout=120.0)

        def _cap():
            if time.time() - self.t0 > MAX_UPTIME_S:
                try:
                    modal.experimental.stop_fetching_inputs()
                except Exception:
                    pass

        @api.get("/ping")
        async def ping():
            _cap()
            r = await client.get(f"{TS_URL}/ping")
            return Response(r.content, r.status_code, media_type="application/json")

        @api.get("/models")
        async def models():
            _cap()
            r = await client.get(f"{TS_MGMT}/models")
            return Response(r.content, r.status_code, media_type="application/json")

        @api.post("/predictions/{model}")
        async def predict(model: str, request: Request):
            _cap()
            body = await request.body()
            r = await client.post(
                f"{TS_URL}/predictions/{model}",
                content=body,
                headers={"Content-Type": request.headers.get("content-type", "")},
            )
            return Response(r.content, r.status_code, media_type="application/json")

        return api


# ---------------------------------------------------------------------------------------------
# SPLIT mode, part 2: Meta's mesh + bone binding (CPU only, no GPU billed). The laptop posts the
# character bundle (char_cfg.yaml, texture.png, mask.png) and gets mesh.json back.
# ---------------------------------------------------------------------------------------------
@app.function(
    cpu=2.0,
    memory=4096,
    scaledown_window=IDLE_SECONDS,
    min_containers=0,
    max_containers=1,
    timeout=600,
)
@modal.concurrent(max_inputs=4)
@modal.asgi_app(requires_proxy_auth=True)
def mesh():
    import shutil
    import tempfile

    from fastapi import FastAPI, File, HTTPException, UploadFile

    api = FastAPI(title="Doodlio mesh (Meta AnimatedDrawings)")

    @api.get("/ping")
    def ping():
        return {"status": "Healthy"}

    @api.post("/mesh")
    async def build(
        char_cfg: UploadFile = File(...),
        texture: UploadFile = File(...),
        mask: UploadFile = File(...),
    ):
        from doodlio.pipeline.errors import PipelineError
        from doodlio.pipeline.mesh import MeshRunner
        from doodlio.pipeline.render import RenderRunner
        from doodlio.pipeline.settings import Settings

        d = pathlib.Path(tempfile.mkdtemp(prefix="bundle-"))
        try:
            for up, name in (
                (char_cfg, "char_cfg.yaml"),
                (texture, "texture.png"),
                (mask, "mask.png"),
            ):
                (d / name).write_bytes(await up.read())
            out = d / "mesh.json"
            runner = MeshRunner(RenderRunner(Settings.from_env()))
            runner.build(d, out)  # validates the result; raises MeshFailed on any problem
            return json.loads(out.read_text())
        except PipelineError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.to_detail()) from exc
        finally:
            shutil.rmtree(d, ignore_errors=True)

    return api


# ---------------------------------------------------------------------------------------------
# ALL-IN-ONE: the whole web app from one GPU container (deploy/modal/doodlio_modal.py).
# ---------------------------------------------------------------------------------------------
@app.cls(**GPU_OPTS)
@modal.concurrent(max_inputs=16)
class Doodlio:
    @modal.enter()
    def start(self):
        self.t0 = time.time()
        self.ts = _start_torchserve()

    @modal.exit()
    def stop(self):
        _stop(self.ts)

    @modal.asgi_app(requires_proxy_auth=True)
    def web(self):
        from doodlio.api import app as fastapi_app

        @fastapi_app.middleware("http")
        async def uptime_cap(request, call_next):
            if time.time() - self.t0 > MAX_UPTIME_S:
                try:
                    modal.experimental.stop_fetching_inputs()  # drain and exit; next request gets a fresh container
                except Exception:
                    pass
            return await call_next(request)

        return fastapi_app
