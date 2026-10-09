# Doodlio

Kid-friendly web app (FAST NUCES FYP 2026). A child uploads or draws a character; Doodlio checks it has
the right limbs (2 arms, 2 legs). If an arm or leg is missing or extra, the image is **discarded** and the
child is shown templates to draw or upload something similar. Good characters move on to the next step.

## Run
```
pip install -r requirements.txt
PYTHONPATH=backend uvicorn doodlio.api:app --reload      # http://127.0.0.1:8000
# or: docker build -t doodlio . && docker run -p 8000:8000 doodlio
```

## Layout
- `web/` landing page (`index.html`) and "Choose your character" (`creator.html`: upload / draw / templates)
- `backend/doodlio/segment.py` ink segmentation; `limbcheck.py` skeleton-based limb counter; `synth.py` synthetic data
- `backend/doodlio/api.py` FastAPI (`/api/analyze`, `/api/templates`, `/api/health`); uploads are processed in memory and never stored
- `backend/tests/` unit, API and Playwright e2e tests

## Classifier (heuristic, not a trained model)
Segment ink, keep the largest figure, skeletonise, find the body core, count skeleton branches that leave it.
4 limbs = ok, fewer = missing, more = extra. Other verdicts: no character, low contrast, multiple characters, too small.
Accuracy on synthetic stick/dress/box/round figures: **223/225 (99%)**; the misses are 3-legged dress figures whose
legs merge. **Accuracy on real children's drawings and photos has not been measured**; expect lower.

## CI/CD
GitHub Actions: `ci.yml` (ruff, pytest on py3.11/3.12, JS syntax check, Playwright e2e) on every PR/push;
`cd.yml` builds the Docker image to GHCR on `v*` tags. Branches: `main` (releases) ← `develop` ← `feature/*`.

## Not built yet
Step 4 (animation, "Coming soon" in the UI), webcam control and chat. `rigger.py` is a stub.
