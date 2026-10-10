"""On-disk sessions. One directory per drawing; purged after a TTL or on request.

Unlike the old classifier (which kept uploads in memory only), the pipeline needs the framed
image, mask, skeleton and character bundle to survive between requests, so they are written under
``Settings.data_dir``. They are never sent anywhere, expire after ``session_ttl_s`` and can be
deleted at once with ``DELETE /api/v2/sessions/{id}``.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path

from .errors import NotFoundError
from .settings import Settings

_ID = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class SessionStore:
    def __init__(self, settings: Settings):
        self.root = settings.data_dir / "sessions"
        self.ttl = settings.session_ttl_s
        self.root.mkdir(parents=True, exist_ok=True)

    def create(self) -> tuple[str, Path]:
        self.purge_expired()
        sid = secrets.token_urlsafe(18)
        d = self.root / sid
        d.mkdir()
        return sid, d

    def path(self, sid: str) -> Path:
        if not _ID.match(sid):
            raise NotFoundError("Unknown session.")
        d = self.root / sid
        if not d.is_dir():
            raise NotFoundError("Unknown or expired session.")
        d.touch()
        return d

    def delete(self, sid: str) -> None:
        shutil.rmtree(self.path(sid), ignore_errors=True)

    def purge_expired(self) -> int:
        now, n = time.time(), 0
        for d in self.root.iterdir():
            try:
                if d.is_dir() and now - d.stat().st_mtime > self.ttl:
                    shutil.rmtree(d, ignore_errors=True)
                    n += 1
            except OSError:
                continue
        return n


def write_json(path: Path, obj: object) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2))
    os.replace(tmp, path)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text())
