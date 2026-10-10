# Doodlio × Meta AnimatedDrawings: implementation status

Branch: `claude/quirky-johnson-bbfwwl` (nothing pushed to `main`/`develop`).
Meta repo (read-only reference clone): `/home/user/facebookresearch/AnimatedDrawings` @ `b859684`.
Last updated: Phases 1-9 implemented; **Phase 3 (real pose inference) is BLOCKED** - see Blockers.

## Phase 1: inspection findings (verified by reading the code, not assumed)

### Doodlio (before this work)
| File | What it really is |
|---|---|
| `backend/doodlio/segment.py` | Classical ink segmentation (darkness map + hysteresis threshold + connected components). No ML. Useful utilities: `to_rgb`, `darkness_map`, `cutout`. |
| `backend/doodlio/limbcheck.py` | Classical limb counter (skeletonise, find thick "core", count branches). Heuristic, no ML. **Rejects** drawings that do not have exactly 2 arms + 2 legs. |
| `backend/doodlio/rigger.py` | 9-line stub returning `{"status": "coming_soon"}`. Confirmed placeholder. |
| `backend/doodlio/api.py` | `/api/analyze` (limb gate), `/api/templates*`, `/api/health`. Uploads processed in memory. |
| `backend/doodlio/synth.py`, `templates.py` | Synthetic child-style drawings + starter templates (useful for tests). |
| `web/creator.html`, `web/js/creator.js` | Upload / draw / template UI -> "Check my character" -> accept/discard by limb count. No framing step. Step 3 "Move it live" = coming soon. |
| Tests | 30 non-e2e tests pass (baseline). 4 Playwright e2e tests could not run at baseline: installed Playwright wants Chromium build 1243, sandbox ships 1194 (environmental, not a code bug). |

### Meta AnimatedDrawings (verified)
* `examples/image_to_annotations.py`: **detector** (`drawn_humanoid_detector`) -> bbox crop -> **segmentation (classical OpenCV: adaptive threshold, morphology, border flood-fill, largest contour; NOT a neural net)** -> **pose estimator** (`drawn_humanoid_pose_estimator`, 17 COCO keypoints) -> 16-joint skeleton -> `texture.png`, `mask.png`, `char_cfg.yaml`, `joint_overlay.png`.
* Models are called over HTTP on a TorchServe at `localhost:8080/predictions/<name>`.
* Mesh creation, ARAP deformation, skinning and retargeting: all in `animated_drawings/model/animated_drawing.py` + `retargeter.py`, driven by the bundle (`char_cfg.yaml`, `mask.png`, `texture.png`) plus a motion cfg and a retarget cfg.
* Rendering: window view (needs display) or **headless Mesa view (`view: {USE_MESA: True}`)**.
* `examples/fixer_app`: Flask + pre-built React bundle (`dist/index.html`, Jinja template) for dragging joints; edits `char_cfg.yaml`.
* Model archives: **not in the repo**. Official URLs: `https://github.com/facebookresearch/AnimatedDrawings/releases/download/v0.0.1/drawn_humanoid_{detector,pose_estimator}.mar` (pose estimator = 374,824,711 bytes; reachable from the cloud sandbox, NOT yet downloaded).
* TorchServe image (`torchserve/Dockerfile`): conda py3.8.13, torch 2.0.0, mmcv-full 1.7.0 (`mim install`), mmdet 2.27.0, mmpose 0.29.0, torchserve, Java.

### Environment facts (cloud sandbox)
* Docker CLI present, **no daemon**; attempt to start `dockerd` was **denied by the sandbox permission classifier** (not worked around).
* Python 3.11/3.12/3.13, `uv`, Node 22 available. Chromium (build 1194) at `/opt/pw-browsers/chromium`.
* `download.pytorch.org` is blocked by the egress proxy (PyPI, GitHub, Docker Hub, conda are reachable).
* Meta's renderer-side deps (pinned) installed in a **separate py3.10 venv** `/home/user/ad-venv` + `libosmesa6` via apt.

### Verified already
* Meta's mesh + ARAP + retarget + headless Mesa render ran on their pre-annotated `char3` with the `dab` motion: 339 frames, 31 s, GIF frames visibly different and deformed. **This is Meta's code on Meta's sample, not yet on a Doodlio-generated bundle.**

### Reuse / replace table
| Component | Decision |
|---|---|
| Doodlio `segment.py`, `limbcheck.py`, `synth.py`, `templates.py` | **Kept in place**, `limbcheck` = evaluation baseline (no longer gates the flow). |
| Doodlio `rigger.py` stub | Replaced by real rigging/bundle module. |
| Doodlio `/api/analyze` | Kept as deprecated baseline route; new pipeline under `/api/v2`. |
| Doodlio `creator.html/js` | Reworked (choose -> frame -> skeleton -> animate). |
| Meta segmentation | Re-implemented faithfully (MIT, attributed) as a module; equivalence test against Meta's own file. |
| Meta detector | **Not used**: manual framing replaces it (per request). |
| Meta pose estimator | Used via TorchServe HTTP client. |
| Meta fixer_app | Adapted (vanilla-JS joint editor in Doodlio's UI) so edits can set `user_confirmed`; embedding Meta's pre-built React bundle would block that. |
| Meta mesh/ARAP/retarget/render | Used unchanged via a subprocess worker in its own py3.10 env (Meta's pins conflict with Doodlio's numpy/scipy). |

## Progress log

| Phase | State | Notes |
|---|---|---|
| 1 Inspect + backup | done | Findings above. Old code kept in place (git history is the backup). |
| 2 Input + manual framing | done | `pipeline/ingest.py`, `framing.py`; UI step 1-2. Validation: empty, unreadable, unsupported type (415), oversize (413), blank (422). Original bytes preserved on disk. No bbox detector. |
| 3 Meta pose estimator | **client done, model NOT run** | `pipeline/pose.py` is an HTTP client for Meta's TorchServe model. Docker/TorchServe files written but **never executed**. The `.mar` (374,824,711 bytes) is **not downloaded**. |
| 4 Framing -> pose -> skeleton -> correction | done against a test double | Skeleton mapping (17 COCO -> Meta's 16 joints), overlay, joint drag -> `user_confirmed`, annotation bundle. |
| 5 Meta mesh / skinning / retarget / render | done and run | Meta's own code, subprocess worker in `/home/user/ad-venv` (py3.10). Real render of a Doodlio-built bundle: 339 frames, ~40-55 s. **Joints in that render were hand-placed, not from Meta's model.** |
| 6 Isolate old code | done | `rigger.py` removed. `segment.py` / `limbcheck.py` kept as evaluation baseline; `/api/analyze` deprecated, still works. |
| 7 Validator hook | done | `pipeline/validation.py`: `Validator` protocol, `PassthroughValidator` default (reports `validated: false`). No validation algorithm implemented. `absent` joints block binding (409), `user_confirmed` is never overridden. |
| 8 Tests | done | See results. |
| 9 README | done | Architecture, diagram, commands, limitations. |

### Test results (last full run)
Env: `DOODLIO_CHROMIUM=/opt/pw-browsers/chromium-1194/chrome-linux/chrome DOODLIO_AD_ROOT=/home/user/facebookresearch/AnimatedDrawings DOODLIO_AD_PYTHON=/home/user/ad-venv/bin/python`

* **Passed:** `pytest` -> 130 passed, 3 skipped, 1 warning (172 s). Includes 5 Playwright e2e and Meta-equivalence + real Meta render tests.
* **Passed without Meta env, without e2e:** 122 passed, 6 skipped, 5 deselected.
* **Could not run (skipped):** `test_torchserve_live.py` - TorchServe with the pose model is not reachable. Its thresholds (median error < 0.05 diag, max < 0.25) are guesses and unvalidated.
* **Lint:** `ruff check` and `ruff format --check` clean; `node --check web/js/creator.js` OK.
* **Failed:** none.

### Not verified (be honest)
* Meta's pose model has never processed a drawing here. The score column of its `keypoints` output is assumed, not observed.
* `docker/torchserve/*` and `scripts/fetch_pose_model.sh` have never been executed.
* No real drawing has gone upload -> Meta pose -> animation. **No end-to-end claim is made.**

## Phase 3 attempt on the Victus 15 (2026-10-10, in progress)
Pre-flight (read-only) found, and what was done about it:
* GPU unusable (driver/library mismatch, no NVIDIA container toolkit) -> **CPU build** (`+cpu` wheels, `TORCH_VARIANT` build arg). A reboot was NOT done.
* Docker daemon runs with `iptables: false` -> `docker/torchserve/compose.hostnet.yaml` + `config.hostnet.properties` (host network, loopback-bound); build with `docker build --network=host`. (`docker compose build` needs `--allow=network.host` via bake, so use plain `docker build`.)
* Base image is Debian 11; its security mirror returns 404 -> Dockerfile now uses `archive.debian.org`. First build failed on this; fixed.
* Docker data stays on `/` (about 20 GB free); not moved. Clone + model live on `/run/media/talha/Games/doodlio-work/doodlio`.
* Model downloaded there; size matches 374,824,711 bytes (no checksum published, so size is the only check).
* Build step 4 (torch/mmcv install) was reached; build result not yet known.

## Blockers
1. No Docker daemon in the cloud sandbox; starting `dockerd` was denied and not worked around.
2. Model archive not downloaded (375 MB) - needs your approval.
3. TorchServe image is multi-GB (torch 2.0, mmcv-full build) - needs your approval and a machine with Docker.

## Remaining
* Pick the machine that runs TorchServe (Victus 15 has Docker) and approve the downloads.
* Run `scripts/pose_check.py` and `test_torchserve_live.py`; fix whatever the real model output breaks (score column, thresholds).
* Process a real drawing end to end and look at the result.
* Plug in your limb validator (`pipeline/validation.py`).
* Delete stale screenshots `docs/screenshots/creator-{accepted,rejected,drawn}.png` (old UI).

## Resume commands
```bash
cd backend && pip install -r ../requirements-dev.txt
# model + service (after approval, on a machine with Docker)
sh scripts/fetch_pose_model.sh
docker compose -f docker/torchserve/compose.yaml up --build
python scripts/pose_check.py path/to/drawing.png
# tests
DOODLIO_CHROMIUM=... DOODLIO_AD_ROOT=... DOODLIO_AD_PYTHON=... pytest
pytest -m "not e2e"
```
