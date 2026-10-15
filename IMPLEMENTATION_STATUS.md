# Doodlio × Meta AnimatedDrawings: implementation status

Iteration 1 is tagged `iteration-1` (commit `2c2f91a` on `main`). Work was done on `claude/quirky-johnson-bbfwwl`, which is now merged into `main`.
Meta repo (read-only reference clone): `/home/user/facebookresearch/AnimatedDrawings` @ `b859684`.
Last updated: scope is now **everything up to the mesh bound over the body** (no animation, per the latest request). Pose model ran for real on CPU TorchServe (Victus 15).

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
| 3 Meta pose estimator | **done, run for real** | `pipeline/pose.py` client + CPU TorchServe image (3.68 GB) on the Victus 15. Real inference on Meta's sample drawings: median joint error < 2% of the image diagonal, max < 5% (`test_torchserve_live.py`); garlic joints checked by eye. The score column (3rd value per keypoint) is confirmed. |
| 4 Framing -> pose -> skeleton -> correction | done against a test double | Skeleton mapping (17 COCO -> Meta's 16 joints), overlay, joint drag -> `user_confirmed`, annotation bundle. |
| 5 Meta mesh + bone binding | **done and run** | `pipeline/mesh.py` + `mesh_worker.py`: Meta's `AnimatedDrawing` builds the mesh (outline + 40x40 interior grid, Delaunay) and binds each triangle to its nearest bone; Doodlio draws `mesh_overlay.png` / `mesh_binding.png` and `mesh.json`. Real run on garlic with pose-model joints: 3246 triangles, all 15 bones bound, 2 unbound; overlay checked by eye, and a test rasterises the mesh and requires IoU > 0.9 with the mask (a flipped mapping fails it). Takes ~23 s on the cloud CPU. **Animation (ARAP/retarget/render) was descoped**; its code stays (one real render of a Doodlio bundle ran earlier, with hand-placed joints). |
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
* Real children's drawings: only Meta's own samples (`garlic.png` and the live-test images) went through the pose model. Doodlio's framing + pose + mesh flow was run on garlic only.
* The pose server and the mesh builder ran on different machines (pose on the Victus, mesh in the cloud sandbox): the sandbox cannot reach the laptop's localhost. A single-machine run of pose + mesh through one API call has not been done.
* The full pytest suite has not been run on the Victus (Python 3.14, no Meta env there).
* Docker image: loads and answers inference; nothing about long-running behaviour, concurrency or GPU.
* CI (`ci.yml`) shows `startup_failure` with 0 jobs on GitHub; root cause not found from here (open the run page for the reason).

## Phase 3 on the Victus 15 (2026-10-10): what happened
* GPU unusable (driver/library mismatch, no NVIDIA container toolkit; fixing it needs a reboot, not done) -> **CPU build** (`+cpu` wheels, `TORCH_VARIANT` build arg).
* Docker runs with `iptables: false` -> host networking: `docker build --network=host`, `docker/torchserve/compose.hostnet.yaml`, `config.hostnet.properties` (loopback only, 1 worker). `docker compose build` needs `--allow=network.host`; plain `docker build` was used.
* Base image is Debian 11, whose mirrors 404 -> Dockerfile uses `archive.debian.org`.
* **mmcv-full must be exactly 1.7.0.** mmpose 0.29.0 asserts `mmcv<=1.7.0`; with the 1.7.2 CPU wheel the workers died on that assertion. There is no CPU wheel for 1.7.0 on torch 2.0.0, so the image compiles it (`MAX_JOBS=3`, slow). An earlier comment in the Dockerfile claiming otherwise was wrong and was replaced.
* Docker data stayed on `/` (about 20 GB free); not moved (judged not safe on a btrfs setup with a nearly full root). Clone and model live on `/run/media/talha/Games/doodlio-work`.
* Model: 374,824,711 bytes, size verified (no checksum is published).
* The `doodlio-pose` container was left running for testing; stop it with `sudo docker stop doodlio-pose` when done.
* A bug found only by running every motion: `jumping_jacks` and `jesse_dance` need different retarget configs (`render.retarget_for`); now covered by a test.

## Limb check (2026-10-13)
`PoseInkValidator` (see README, "Limb check") is the default validator: a bundled 66 KB model, numpy only. It sets
`needs_review` and the UI asks the child to look again; it changes no joint and blocks nothing. Tests: forest vs
scikit-learn parity, golden feature values, validator behaviour (flag / no flag / no scores / crash / other frame
size / bundled model), pipeline exposure, and a browser test of the prompt (dismiss + continue). Measured results and
limits: `docs/limb_checker_results.md`. Not verified: other children's drawings; the prompt in a real session on a
single machine with the real pose model (the model was only scored through the scripts).

## Scope change: animation descoped
Request: "i dont need any action performed by character just want everything till mesh over body". The UI's step 4 is now "Mesh over body". `POST /animate` and the render code are kept, untested by the UI.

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


## Web look and pages (Oct 2026)
* Restyled to the POC's look: cream paper, dark-brown ink, coral / sun yellow / mint / sky / lavender, chunky inked buttons with offset shadows (neo-brutalist "doodle" style), frosted-glass chips on the landing hero, scroll reveals, a "working on it" pill while the server works, confetti when the mesh is built, a mascot whose eyes follow the cursor.
* Pages: **Home**, **creator** (4 steps, unchanged behaviour, plus "Save to My Characters" after the mesh), **My Characters** (saved in this browser's localStorage only), **Templates**. Studio, Stories and live-motion pages are not built and are not linked.
* Starter templates are 6 simple children's drawings from Meta's Amateur Drawings Dataset (CC BY-NC 4.0, attribution on the Templates page), cropped, paper turned white, 4 grey levels. They replace the synthetic ones. The deprecated `/api/analyze` baseline rejects 3 of them (odd poses), so the template test now checks that the creator accepts each one and its default frame has no warnings. Whether Meta's pose model gives a good skeleton on each has not been checked here (no pose server in the cloud sandbox).
* Playful extras (all in `web/js/site.js`, plain JS): rotating "did you know?" tips and two toys (fidget spinner, bubble pop) in a card that appears only when the server takes over 0.7 s; Doodle, a corner mascot that cheers, worries and tells fun facts (not on the home page, which has its own big mascot); a page-flip wipe between pages; a sparkle trail behind the mouse with an on/off wand button in the nav; press the logo five times for a secret. All of them are skipped for visitors with reduced-motion set; the site is light-only.
* Landing-page chips "Character Voice" and "Live Motion" are marked "soon"; "AI Rigging" is the real skeleton step.

## Iteration 1 (tag `iteration-1`)
- Scope: drawing -> manual frame -> Meta pose model -> skeleton and joint fix -> Meta mesh bound to the bones and drawn over the body. Animation is out of scope for this iteration.
- Also in: neutral "take another look" limb check (bundled model, never blocks), restyled website (Home, creator, My Characters, Templates).
- Known gap: GitHub Actions runs fail with `startup_failure` before any job starts (repo or account setting), so CI has not run green yet.
