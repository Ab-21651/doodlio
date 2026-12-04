# Doodlio on Modal (L4, 7-minute idle shutdown)

Everything runs in one Modal container on an **L4** GPU: the web app, the TorchServe pose model and Meta's mesh stage.

## Using it
1. `~/.config/doodlio-modal.env` holds `DOODLIO_URL`, `MODAL_KEY`, `MODAL_SECRET` (a Modal *proxy-auth token*; never commit it).
2. `./doodlio` opens `http://127.0.0.1:8000`. The first request wakes the GPU (first cold start after a deploy can take several minutes while Modal pulls the image; normal wakes are about 1-3 minutes). After 7 idle minutes it sleeps again.
3. `./doodlio stop` is the kill switch (stops the Modal app immediately).

## Why credits cannot leak
- The endpoint requires proxy-auth: requests without the token get `401` at Modal's edge and **no container starts**.
- `scaledown_window=420`, `min_containers=0`, `max_containers=1`, no schedules, no retries, no keep-warm.
- Hard cap: a container stops taking requests after 2 hours of life; `startup_timeout=420` and `timeout=600` bound stuck boots/requests.
- Workspace limits (Modal dashboard): usage limit $30, spend limit $0 (workloads stop when credits run out).

## Deploy
`DOODLIO_SRC=<folder with backend/ and web/> MODAL_PROFILE=doodlio modal deploy modal_app.py`
