"""Local door to Doodlio on Modal.

Run this, then open http://127.0.0.1:8000 . Your request carries the Modal proxy-auth token, which is the
ONLY thing that can wake the L4 GPU. Nobody else (bots, crawlers, link scanners) can start a container:
Modal rejects them with 401 before anything boots. When you stop using it, the GPU shuts itself down after
7 idle minutes. Nothing here polls or pings in the background: no request from you = no wake.

Needs ~/.config/doodlio-modal.env with DOODLIO_URL, MODAL_KEY, MODAL_SECRET (never commit it).
"""

import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

ENV = os.path.expanduser("~/.config/doodlio-modal.env")
cfg = dict(l.strip().split("=", 1) for l in open(ENV) if "=" in l)
URL, KEY, SECRET = cfg["DOODLIO_URL"].rstrip("/"), cfg["MODAL_KEY"], cfg["MODAL_SECRET"]
PORT = int(os.environ.get("PORT", "8000"))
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
client = httpx.Client(timeout=httpx.Timeout(330.0, connect=30.0), follow_redirects=True)
last = {"t": 0.0}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _go(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        headers["Modal-Key"], headers["Modal-Secret"] = KEY, SECRET
        if time.time() - last["t"] > 400:
            print(
                f"[{time.strftime('%H:%M:%S')}] waking Doodlio on Modal (cold start can take 1-3 min) ...",
                flush=True,
            )
        # Retry only transport/cold-start failures, at most twice more. Never loops forever.
        for attempt in range(3):
            try:
                r = client.request(self.command, URL + self.path, headers=headers, content=body)
                if r.status_code in (502, 503, 504) and attempt < 2:
                    time.sleep(5)
                    continue
                break
            except httpx.TransportError as e:
                if attempt == 2:
                    self.send_error(504, f"Doodlio on Modal did not answer: {e.__class__.__name__}")
                    return
                time.sleep(5)
        last["t"] = time.time()
        out = r.content
        self.send_response(r.status_code)
        for k, v in r.headers.items():
            if k.lower() not in HOP:
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = _go

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(
        f"Doodlio door open on http://127.0.0.1:{PORT}  ->  {URL}\n(first request wakes the GPU; it sleeps again after 7 idle minutes)",
        flush=True,
    )
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
