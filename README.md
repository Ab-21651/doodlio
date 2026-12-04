# Doodlio

Kid-friendly web app (FAST NUCES FYP 2026). A child uploads or draws a character, places it in a frame,
checks the skeleton, and sees Meta's mesh wrapped over the body. The heavy lifting is **Meta's
AnimatedDrawings**: its pretrained pose estimator finds the joints, its mesh generator and bone binding build the
body mesh. Doodlio adds the child-facing flow, the framing step, joint correction and a hook for a future
limb-validation module.

> **Status (read this first).** The pipeline runs up to the **mesh bound over the body** (animation was
> descoped on request; its code and `/animate` endpoint remain but the UI no longer offers it). Meta's pose model
> has been run for real, on a CPU TorchServe container, on Meta's sample drawing. Real children's drawings have
> not been tried. See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for what was and was not verified.

## Architecture

```
 ┌────────── browser (web/creator.html + js/creator.js) ───────────┐
 │ 1 Choose → 2 Frame → 3 Skeleton (drag joints) → 4 Mesh over body │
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
| Mesh + bone binding (triangle -> nearest bone) | `pipeline/mesh.py` + `mesh_worker.py` | **Meta's `AnimatedDrawing`, unchanged**, run in a subprocess; Doodlio reads and draws the result |
| (Descoped) ARAP, retargeting, rendering | `pipeline/render.py` + `render_worker.py` | Meta, unchanged. Endpoint kept, UI removed |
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

## Quick start on Windows

1. Install Python 3.11 or 3.12 from python.org (tick "Add to PATH").
2. `git clone https://github.com/Ab-21651/doodlio.git`
3. Double-click **`Run Doodlio.bat`**. The first run installs the packages; the browser then
   opens at http://127.0.0.1:8000. Close the window to stop Doodlio.

Without the Modal token file it runs the **interface only**: every page works, and the skeleton
step says the pose model is not available. With the token file at
`%USERPROFILE%\.config\doodlio-modal.env` (ask the team; never commit it) it runs the full app,
with the pose model and mesh builder on Modal (see `deploy/modal/README.md`).

## Setup

### 1. The app (no model, no renderer): enough to run most tests
```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
PYTHONPATH=backend uvicorn doodlio.api:app --reload      # http://127.0.0.1:8000
```
Without the next two steps the UI works up to "Continue" on the frame step and then reports, in plain words,
that the pose service is not running.

### 2. Meta's pose model (TorchServe via Docker). Run for real on CPU (see the status file)
```
scripts/fetch_pose_model.sh        # downloads models/drawn_humanoid_pose_estimator.mar (374,824,711 bytes, size-checked)
docker compose -f docker/torchserve/compose.yaml up --build     # first build is long (mmcv-full 1.7.0 is compiled on CPU)
# if your Docker has iptables disabled (host networking needed):
#   docker build --network=host -t doodlio-torchserve docker/torchserve   # then compose.hostnet.yaml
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

### 3. Meta's package (mesh builder; renderer if you re-enable animation)
```
git clone https://github.com/facebookresearch/AnimatedDrawings.git
python3.10 -m venv ad-venv && ad-venv/bin/pip install -e AnimatedDrawings
sudo apt install libosmesa6            # only needed for the (descoped) video render; the mesh stage needs no GL
export DOODLIO_AD_ROOT=$PWD/AnimatedDrawings
export DOODLIO_AD_PYTHON=$PWD/ad-venv/bin/python
```
It must be a separate environment: Meta pins numpy 1.24, scipy 1.10, shapely 1.8 etc., which clash with the app's.
The app calls it as a subprocess (`pipeline/mesh_worker.py`, `pipeline/render_worker.py`). Each motion is paired
with the retarget config of its BVH family (`render.retarget_for`); the mesh stage only needs *a* valid pair.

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
| `DOODLIO_LIMB_MODEL` | bundled | limb check: empty = bundled model, `off` = no check, or a model JSON path |

## API (`/api/v2`)
`POST /sessions` (multipart `file`) → `PUT /sessions/{id}/frame` (`scale, tx, ty`) → `POST /sessions/{id}/process`
→ `GET|PUT /sessions/{id}/skeleton` → `POST /sessions/{id}/mesh` (async, 202) → `GET /sessions/{id}/mesh`
(`none|running|done|error`, with a summary: triangles per bone, bones without triangles, unbound triangles) →
`GET /sessions/{id}/files/{working|framed|mask|overlay|texture|mesh_overlay|mesh_binding}.png|mesh.json` →
`DELETE /sessions/{id}`. (`POST /sessions/{id}/animate` + `GET .../animation` still exist, unused by the UI.)
`mesh.json` holds vertices in bundle-texture pixels (x right, y down), triangles, the bone each triangle follows
and the joints, so your own code can reuse the mesh.
`GET /health` reports pose service and renderer status. Errors are `{"detail": {"code", "message"}}` with
503 for "service not running / model missing" and 422 for "no body / more than one figure / paper in frame".

The old `/api/analyze` (classical limb counter) is kept as a deprecated **evaluation baseline**; it no longer
gates anything.

## Limb check ("take another look")
After the skeleton step, a small model decides whether the child should look at their drawing again. It runs as a
`LimbValidator` (`pipeline/pose_ink_validator.py`): per body part it looks at how much ink is at the end of each limb
and along its bone, and at ink the skeleton does not explain, then two small random forests (numpy only, bundled as
`backend/doodlio/assets/limb_checker.json`, 66 KB) give "something is missing" / "something is extra". If either
fires the UI shows *"Take another look at your picture. Does your character have everything it needs…"* with
**It looks fine to me** and **Try another picture**. It never says why, never marks a joint absent and never blocks
the mesh.

* Switch it off: `DOODLIO_LIMB_MODEL=off`; use another model file: `DOODLIO_LIMB_MODEL=/path/model.json`.
* If the model file cannot be read the app carries on without the check (`/api/v2/health` shows the active validator).
* Measured on the team's own 59 paper drawings (one drawer, never trained on): 22/22 missing-limb and 11/16
  extra-limb drawings prompted, 16/21 normal drawings left alone. Small test, one drawer: see
  `docs/limb_checker_results.md` for the numbers, the method and the limits.
* Retrain / re-export: `scripts/make_limb_variants.py` -> `scripts/limb_checker.py features` ->
  `scripts/export_limb_model.py` (needs scikit-learn; the app itself does not).

## The validator integration point
`pipeline/validation.py` defines `LimbValidator.validate(ValidationContext) -> ValidationReport`. It runs in
`PipelineService.process`, after the skeleton exists and before any mesh binding. It receives the framed image,
Meta's mask, the skeleton (positions + per-joint confidence) and the frame geometry; it returns a status per
joint (`ok` / `uncertain` / `absent`) and per bone (with `coverage`), and optional regions. Rules enforced by
`apply_report`:
* a validator can never overwrite `user_confirmed` (the child's word wins);
* `absent` joints block animation (HTTP 409 `unresolved_joints`) until the child confirms or moves them;
* the default `PassthroughValidator` changes nothing and says `validated: false`.

The app uses `PoseInkValidator` (above) by default; plug another one in with `PipelineService(..., validator=...)`.
`ValidationContext` also carries the pose model's raw 17 keypoints, and `ValidationReport.needs_review` is the
"ask the child to look again" flag. `limbcheck.py` (the old counter) is the baseline to compare against.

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
* Meta's pose model has been run through this code only on Meta's own sample drawings. Real children's drawings
  and non-humanoid drawings are untested.
* Meta binds each triangle to the nearest bone *through the mask*, so a bone placed outside the drawn body gets no
  triangles (reported as `bones_without_triangles`) and a triangle no bone reaches falls to Meta's last joint
  (reported as `unbound_triangles`, shown grey).
* Mask quality is Meta's classical segmentation: it needs reasonably dark lines on plain paper, one character per
  frame, and the paper edge outside the frame. Thin, light or open outlines can leave holes.
* Meta's pose model was trained on drawn humanoids: non-humanoid drawings (animals, objects) are out of scope.
* Meta aborts on 0 or >1 skeletons; Doodlio turns that into a friendly 422.
* Rendering takes tens of seconds on CPU (339 frames); one render at a time.
* Sessions are stored on the server for up to an hour (the old "never stored" claim no longer holds); delete with
  "Start over" or `DELETE /sessions/{id}`.
* Accuracy of the old limb counter: 223/225 on synthetic figures, **never measured on real children's drawings**.
* The limb check was trained on edited copies of ~190 drawings and tested on 59 drawings from one person on lined
  paper: it prompts on most problems but also on about a quarter of normal drawings, and it cannot tell a missing
  limb from an extra one. Not measured on other children's drawings.
* Docker/TorchServe: built and run on one machine (CachyOS, CPU) only. mmcv-full must be exactly 1.7.0 (mmpose
  0.29.0 rejects 1.7.1+, and there is no CPU wheel for 1.7.0 so the image compiles it).
* Webcam control and chat are not built.

## Layout
- `web/` landing page, the 4-step creator, and the My Characters and Templates pages (plain HTML/CSS/JS, no build step; `js/site.js` holds the shared nav, footer and small animations)
- `backend/doodlio/pipeline/` the Meta-based pipeline; `api_v2.py` its HTTP layer
- `backend/doodlio/segment.py`, `limbcheck.py`, `synth.py`, `api.py`: baseline classifier, synthetic drawings; `templates.py` serves the starter drawings in `assets/templates/`
- `docker/torchserve/`, `scripts/`: model serving and helpers
- `backend/tests/`: unit, API, Meta-integration and Playwright tests

## CI/CD
GitHub Actions: `ci.yml` (ruff, pytest on py3.11/3.12, JS syntax check, Playwright e2e) on every PR/push; Meta-dependent
tests skip there. `cd.yml` builds the app image to GHCR on `v*` tags (the image has neither the renderer nor the pose
model). Branches: `main` (releases) ← `develop` ← `feature/*`.

## Credits and licences
Pose model, mesh/ARAP/retargeting/rendering and the segmentation algorithm: Meta AnimatedDrawings
(MIT, Copyright (c) Meta Platforms, Inc. and affiliates). Their model terms apply to the `.mar` weights.
