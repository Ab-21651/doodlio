"""Doodlio on Modal: the whole system (FastAPI app + TorchServe pose model + Meta mesh stage) on one L4.

COST SAFETY (read before changing anything):
  * L4 is the cheapest GPU that fits. One container at most (max_containers=1).
  * Scales to zero after 7 minutes with no requests (scaledown_window=420). min_containers=0, no buffer.
  * No schedules, no cron, no retries, no background wakers anywhere in this file.
  * The web endpoint requires Modal proxy-auth tokens, so strangers/bots are rejected at Modal's edge
    BEFORE any container starts. Only requests carrying Modal-Key/Modal-Secret can wake the GPU.
  * Hard stop: after MAX_UPTIME_S the container stops taking new inputs and exits (bounded cost even if
    someone keeps a tab polling forever). startup_timeout / timeout bound a stuck boot or request.
Kill switch:  modal app stop doodlio --profile doodlio

Deploy:  DOODLIO_SRC=<folder containing backend/ and web/>  MODAL_PROFILE=doodlio modal deploy modal_app.py
"""
import json
import os
import pathlib
import subprocess
import time
import urllib.request

import modal

APP_NAME = "doodlio"
GPU = "L4"
IDLE_SECONDS = 420          # 7 minutes
MAX_UPTIME_S = 2 * 60 * 60  # hard cap per container life
AD_COMMIT = "b859684"       # Meta AnimatedDrawings (archived) pinned
MAR_URL = "https://github.com/facebookresearch/AnimatedDrawings/releases/download/v0.0.1/drawn_humanoid_pose_estimator.mar"

SRC = pathlib.Path(os.environ.get("DOODLIO_SRC", pathlib.Path(__file__).parent / "src"))  # has backend/ and web/

TORCH = "torch==1.13.1+cu117 torchvision==0.14.1+cu117"
MMCV_LINKS = "https://download.openmmlab.com/mmcv/dist/cu117/torch1.13.0/index.html"

image = (
    modal.Image.from_registry("python:3.11-slim-bookworm")
    .apt_install(
        "git", "curl", "ca-certificates", "build-essential",
        "openjdk-17-jre-headless",
        "libgl1", "libglib2.0-0", "libegl1", "libsm6", "libxext6", "libxrender1",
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
    .run_commands("uv pip install --python /opt/ad/bin/python 'setuptools<70' wheel")  # Meta's code imports pkg_resources
    # --- Doodlio application (python 3.11 base) ---
    .pip_install(
        "numpy>=1.26", "pillow>=10.3", "scipy>=1.11", "scikit-image>=0.22",
        "opencv-python-headless>=4.9", "fastapi>=0.110", "uvicorn[standard]>=0.29",
        "python-multipart>=0.0.9", "httpx>=0.27", "pyyaml>=6",
    )
    .env({
        "PYTHONPATH": "/srv/doodlio/backend",
        "DOODLIO_TORCHSERVE_URL": "http://127.0.0.1:8080",
        "DOODLIO_AD_ROOT": "/opt/AnimatedDrawings",
        "DOODLIO_AD_PYTHON": "/opt/ad/bin/python",
        "DOODLIO_DATA_DIR": "/tmp/doodlio-data",
    })
    .add_local_dir(SRC / "backend" / "doodlio", "/srv/doodlio/backend/doodlio",
                   ignore=["**/__pycache__", "**/*.pyc"])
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


def _get(url, timeout=3):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode()


@app.cls(
    gpu=GPU,
    scaledown_window=IDLE_SECONDS,   # idle -> container exits after 7 min without requests
    min_containers=0,                # never keep anything warm
    max_containers=1,                # never more than one GPU container
    timeout=600,                     # max seconds for any single request
    startup_timeout=420,             # a stuck boot is killed, not billed forever
    # no retries=, no schedule=: nothing can restart or wake this on its own
)
@modal.concurrent(max_inputs=16)
class Doodlio:
    @modal.enter()
    def start(self):
        self.t0 = time.time()
        os.makedirs("/tmp/ts", exist_ok=True)
        with open("/tmp/ts/config.properties", "w") as f:
            f.write(TS_CONFIG)
        env = dict(os.environ, PATH="/opt/pose/bin:" + os.environ["PATH"])
        self.ts = subprocess.Popen(
            ["/opt/pose/bin/torchserve", "--start", "--foreground", "--ncs",
             "--model-store", "/models", "--ts-config", "/tmp/ts/config.properties"],
            env=env, stdout=open("/tmp/ts/out.log", "w"), stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 300
        ready = False
        while time.time() < deadline and self.ts.poll() is None:
            try:
                info = json.loads(_get("http://127.0.0.1:8081/models/drawn_humanoid_pose_estimator"))
                workers = info[0].get("workers", [])
                if workers and all(w.get("status") == "READY" for w in workers):
                    ready = True
                    break
            except Exception:
                pass
            time.sleep(2)
        if not ready:
            tail = open("/tmp/ts/out.log").read()[-1500:]
            raise RuntimeError("TorchServe did not become ready; stopping container (no retry loop).\n" + tail)

    @modal.exit()
    def stop(self):
        try:
            self.ts.terminate()
        except Exception:
            pass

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
