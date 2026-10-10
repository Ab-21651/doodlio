# Doodlio

Kid-friendly web app (FAST NUCES FYP 2026). A child uploads or draws a character, places it in a frame,
checks the skeleton, and watches it move. The heavy lifting is **Meta's AnimatedDrawings**: its pretrained
pose estimator finds the joints, its mesh / ARAP / retargeting / renderer animates the drawing. Doodlio adds
the child-facing flow, the framing step, joint correction and a hook for a future limb-validation module.

> **Status (read this first).** Everything except the pose model is exercised end to end. Meta's pretrained
> pose model has **not been run yet** on this code: it needs Docker or a local TorchServe install, which the
> development sandbox did not have. See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for exactly what
> was and was not verified.

## Architecture

```
 ┌────────── browser (web/creator.html + js/creator.js) ───────────┐
 │ 1 Choose  →  2 Frame  →  3 Skeleton (drag joints)  →  4 Animate │
 └──────────────┬───────────────────────────────────────────────────┘
                │ /api/v2 (FastAPI, backend/doodlio/api_v2.py)
 ┌──────────────▼───────────────────────────────────────────────────┐
 │ PipelineService (pipeline/service.py), one folder per session    │
 │                                                                  │
 │ ingest ─► framing ─► meta_segment ─► pose client ─► skeleton     │
 │ (checks,  (child's    (Meta's         (HTTP)         (16 joints, │
 │  keeps    move/zoom,   classical                      status per │
 │  original) no bbox     OpenCV, NOT                    joint)     │
 │            detector)   a neural net)                     │       │
 │                                                          ▼       │
 │                              LimbValidator (future, see below)   │
 │                                                          │       │
 │                          joint correction (child confirms/drags) │
 │                                                          ▼       │
 │                       bundle: texture.png + mask.png + char_cfg.yaml
 └────────────┬─────────────────────────────┬───────────────────────┘
              │ subprocess                  │ HTTP, loopback only
   ┌──────────▼───────────┐      ┌──────────▼───────────────┐
   │ Meta AnimatedDrawings│      │ TorchServe (Docker)      │
   │ mesh, ARAP, retarget,│      │ drawn_humanoid_pose_     │
   │ headless Mesa render │      │ estimator.mar            │
   │ (own py3.10 env)     │      │ (Meta's pretrained model)│
   └──────────────────────┘      └──────────────────────────┘
```

| Stage | Module | Whose code |
|---|---|---|
| Input checks (format, size, blank, EXIF), original kept untouched | `pipeline/ingest.py` | Doodlio |
| Framing: one similarity transform (scale, tx, ty) replaces Meta's detector | `pipeline/framing.py` | Doodlio |
| Character mask | `pipeline/meta_segment.py` | Meta's algorithm, ported (MIT). Classical OpenCV, **not** a neural net |
| 17 COCO keypoints | `pipeline/pose.py` → TorchServe | **Meta's pretrained model** (we only write the client) |
| 16-joint skeleton, statuses, `char_cfg.yaml` | `pipeline/skeleton.py` | Meta's joint mapping, Doodlio's data model |
| Joint editor | `web/js/creator.js` | Inspired by Meta's `fixer_app` (vanilla JS so edits can set `user_confirmed`) |
| Mesh, skinning (ARAP), retargeting, rendering | `pipeline/render.py` + `render_worker.py` | **Meta, unchanged**, run in a subprocess |
| Limb validation hook | `pipeline/validation.py` | Doodlio (interface only, see below) |

### Why the frame matters
Meta crops the drawing with a neural detector before segmenting. Doodlio has no detector (by design), so the
**child's frame is the crop**. Meta's segmentation floods in from the frame border, so if the paper's own edge is
inside the frame, the "character" becomes the whole sheet and the animation is a wobbling piece of paper. Doodlio
detects this (`background_in_frame` warning, `mask_is_background` error) and asks the child to zoom in. The
frame is a framing aid, not a mask.

## Requirements

| Piece | Needed for | Version |
|---|---|---|
| Python | the app and tests | 3.11+ (tested on 3.12) |
| `pip install -r requirements.txt` | the app | FastAPI, Pillow, OpenCV (headless), SciPy, scikit-image, httpx, PyYAML |
| **Docker** | Meta's pose model (TorchServe) | any recent Docker Engine / Docker Desktop. **No Docker → no pose estimates** (or use Meta's Docker-free macOS script, below) |
| PyTorch 2.0.0, mmcv-full 1.7.0, mmdet 2.27.0, mmpose 0.29.0, TorchServe, Java | inside the TorchServe image | pinned by Meta, installed by the image, not on your host |
| AnimatedDrawings checkout + its own Python env | the renderer | Python 3.10 verified (Meta recommends 3.8.13) |
| `libosmesa6` (Linux) | headless rendering | `apt install libosmesa6`. On a desktop with a display Meta's window view also works |
| Disk | model + image | model 375 MB; the TorchServe image is several GB (mmcv-full compiles) |

Nothing here is downloaded automatically. Each step below is run by you.

## Setup

### 1. The app (no model, no renderer): enough to run most tests
```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
PYTHONPATH=backend uvicorn doodlio.api:app --reload      # http://127.0.0.1:8000
```
Without the next two steps the UI works up to "Continue" on the frame step and then reports, in plain words,
that the pose service is not running.

### 2. Meta's pose model (TorchServe via Docker). **Not yet executed by the authors**
```
scripts/fetch_pose_model.sh        # downloads models/drawn_humanoid_pose_estimator.mar (374,824,711 bytes, size-checked)
docker compose -f docker/torchserve/compose.yaml up --build     # first build is long
curl http://127.0.0.1:8080/ping                                  # {"status": "Healthy"}
curl http://127.0.0.1:8081/models                                # lists drawn_humanoid_pose_estimator
```
**Where the model file goes:** `models/drawn_humanoid_pose_estimator.mar` in the repo root (git-ignored). The
compose file mounts `./models` read-only as TorchServe's model store. Official source:
`https://github.com/facebookresearch/AnimatedDrawings/releases/download/v0.0.1/drawn_humanoid_pose_estimator.mar`.
The detector `.mar` is **not** needed. The Dockerfile follows Meta's own (`AnimatedDrawings/torchserve/Dockerfile`)
and keeps its version pins. Ports are bound to `127.0.0.1` only.

Docker-free alternative: on macOS, Meta ships `torchserve/setup_macos.sh` in the AnimatedDrawings repo.

Check the real model on one image (prints joints, writes an overlay):
```
PYTHONPATH=backend python scripts/pose_check.py my_drawing.png overlay.png
```

### 3. Meta's renderer (mesh, retargeting, video)
```
git clone https://github.com/facebookresearch/AnimatedDrawings.git
python3.10 -m venv ad-venv && ad-venv/bin/pip install -e AnimatedDrawings
sudo apt install libosmesa6            # Linux, headless rendering
export DOODLIO_AD_ROOT=$PWD/AnimatedDrawings
export DOODLIO_AD_PYTHON=$PWD/ad-venv/bin/python
```
It must be a separate environment: Meta pins numpy 1.24, scipy 1.10, shapely 1.8 etc., which clash with the app's.
The app calls it as a subprocess (`pipeline/render_worker.py`). Motions offered are Meta's own (`dab`, `jumping`,
`wave_hello`, ...); retargeting uses Meta's `fair1_ppf`.

## Configuration (environment variables, all optional)

| Variable | Default | Meaning |
|---|---|---|
| `DOODLIO_DATA_DIR` | `<tmp>/doodlio-sessions` | per-session files |
| `DOODLIO_SESSION_TTL_S` | `3600` | sessions older than this are purged |
| `DOODLIO_FRAME_SIZE` | `1000` | side of the square frame sent to the pose model |
| `DOODLIO_TORCHSERVE_URL` / `DOODLIO_TORCHSERVE_MGMT_URL` | `http://127.0.0.1:8080` / `:8081` | pose service |
| `DOODLIO_POSE_MODEL` | `drawn_humanoid_pose_estimator` | model name |
| `DOODLIO_ALLOW_REMOTE_POSE` | off | the client refuses non-loopback hosts unless this is `1` |
| `DOODLIO_AD_ROOT`, `DOODLIO_AD_PYTHON` | unset | Meta checkout and its Python (renderer) |
| `DOODLIO_RENDER_TIMEOUT_S` | `300` | renderer subprocess limit |

## API (`/api/v2`)
`POST /sessions` (multipart `file`) → `PUT /sessions/{id}/frame` (`scale, tx, ty`) → `POST /sessions/{id}/process`
→ `GET|PUT /sessions/{id}/skeleton` → `POST /sessions/{id}/animate` → `GET /sessions/{id}/animation` →
`GET /sessions/{id}/files/{working|framed|mask|overlay}.png|animation.gif` → `DELETE /sessions/{id}`.
`GET /health` reports pose service and renderer status. Errors are `{"detail": {"code", "message"}}` with
503 for "service not running / model missing" and 422 for "no body / more than one figure / paper in frame".

The old `/api/analyze` (classical limb counter) is kept as a deprecated **evaluation baseline**; it no longer
gates anything.

## Future limb validation: the integration point
`pipeline/validation.py` defines `LimbValidator.validate(ValidationContext) -> ValidationReport`. It runs in
`PipelineService.process`, after the skeleton exists and before any mesh binding. It receives the framed image,
Meta's mask, the skeleton (positions + per-joint confidence) and the frame geometry; it returns a status per
joint (`ok` / `uncertain` / `absent`) and per bone (with `coverage`), and optional regions. Rules enforced by
`apply_report`:
* a validator can never overwrite `user_confirmed` (the child's word wins);
* `absent` joints block animation (HTTP 409 `unresolved_joints`) until the child confirms or moves them;
* the default `PassthroughValidator` changes nothing and says `validated: false`.

**No validation algorithm is implemented.** Plug yours in by passing it to `PipelineService(..., validator=...)`.
`limbcheck.py` (the old counter) is the baseline to compare against.

## Tests
```
pytest -m "not e2e"                       # unit + API tests, no Meta needed
DOODLIO_AD_ROOT=... DOODLIO_AD_PYTHON=... pytest -m "not e2e"   # + Meta equivalence tests + real Meta render
playwright install chromium && pytest -m e2e                    # browser flow (DOODLIO_CHROMIUM=/path/to/chrome if needed)
DOODLIO_AD_ROOT=... pytest backend/tests/test_torchserve_live.py   # real pose model, needs TorchServe up
```
Tests that use `FakePoseEstimator` / a stub renderer are labelled as test doubles in their docstrings: they prove
Doodlio's plumbing, not Meta's model. Markers: `e2e`, `meta_render`, `needs_torchserve`.

## Limitations (honest list)
* Meta's pose model has not yet been run through this code (see status file). Joint-format assumptions (e.g. that
  the keypoint score is a third column) are handled both ways but unverified.
* Mask quality is Meta's classical segmentation: it needs reasonably dark lines on plain paper, one character per
  frame, and the paper edge outside the frame. Thin, light or open outlines can leave holes.
* Meta's pose model was trained on drawn humanoids: non-humanoid drawings (animals, objects) are out of scope.
* Meta aborts on 0 or >1 skeletons; Doodlio turns that into a friendly 422.
* Rendering takes tens of seconds on CPU (339 frames); one render at a time.
* Sessions are stored on the server for up to an hour (the old "never stored" claim no longer holds); delete with
  "Start over" or `DELETE /sessions/{id}`.
* Accuracy of the old limb counter: 223/225 on synthetic figures, **never measured on real children's drawings**.
* The Docker/TorchServe files and `fetch_pose_model.sh` have not been executed.
* Webcam control and chat are not built.

## Layout
- `web/` landing page and the 4-step creator
- `backend/doodlio/pipeline/` the Meta-based pipeline; `api_v2.py` its HTTP layer
- `backend/doodlio/segment.py`, `limbcheck.py`, `synth.py`, `templates.py`, `api.py`: baseline classifier, synthetic drawings, starter templates
- `docker/torchserve/`, `scripts/`: model serving and helpers
- `backend/tests/`: unit, API, Meta-integration and Playwright tests

## CI/CD
GitHub Actions: `ci.yml` (ruff, pytest on py3.11/3.12, JS syntax check, Playwright e2e) on every PR/push; Meta-dependent
tests skip there. `cd.yml` builds the app image to GHCR on `v*` tags (the image has neither the renderer nor the pose
model). Branches: `main` (releases) ← `develop` ← `feature/*`.

## Credits and licences
Pose model, mesh/ARAP/retargeting/rendering and the segmentation algorithm: Meta AnimatedDrawings
(MIT, Copyright (c) Meta Platforms, Inc. and affiliates). Their model terms apply to the `.mar` weights.
