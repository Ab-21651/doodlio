"""``write_json`` must survive Windows' "target is open by another thread" rename failures."""

import os

import pytest

from doodlio.pipeline import store


def test_write_json_retries_when_the_target_is_briefly_locked(tmp_path, monkeypatch):
    real, calls = os.replace, {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] <= 3:  # what Windows does while a reader holds the file open
            raise PermissionError(13, "Access is denied")
        return real(src, dst)

    monkeypatch.setattr(store.os, "replace", flaky)
    p = tmp_path / "state.json"
    store.write_json(p, {"status": "done"})
    assert store.read_json(p) == {"status": "done"} and calls["n"] == 4
    assert list(tmp_path.glob("*.tmp")) == []  # no stray temp file left behind


def test_write_json_gives_up_with_the_real_error_if_it_stays_locked(tmp_path, monkeypatch):
    monkeypatch.setattr(store.time, "sleep", lambda s: None)  # keep the test fast

    def locked(src, dst):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(store.os, "replace", locked)
    with pytest.raises(PermissionError):
        store.write_json(tmp_path / "state.json", {"x": 1})
