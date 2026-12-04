"""Contract tests for the client of Meta's TorchServe pose service.

A tiny local HTTP server plays TorchServe's *HTTP contract* (routes and JSON shapes taken from
Meta's ``image_to_annotations.py``). This proves how Doodlio reacts to each response; it does NOT
prove Meta's model works. Real inference lives in ``test_torchserve_live.py`` (needs a server).
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from doodlio.pipeline.pose import (
    MultipleSkeletons,
    NoSkeletonDetected,
    PoseModelMissing,
    PoseResponseError,
    PoseServiceError,
    PoseServiceUnavailable,
    TorchServePoseEstimator,
    parse_pose_response,
)

KP = [[10.0 * i, 5.0 * i, 0.9] for i in range(17)]


class Handler(BaseHTTPRequestHandler):
    status = 200
    body: bytes = b"[]"
    seen: list = []

    def log_message(self, *a):  # silence
        pass

    def _send(self):
        self.send_response(type(self).status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(type(self).body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        type(self).seen.append(
            (self.path, self.headers.get("Content-Type", ""), self.rfile.read(n))
        )
        self._send()

    def do_GET(self):
        if self.path == "/ping":
            type(self).status, type(self).body = 200, b'{"status":"Healthy"}'
        elif self.path == "/models":
            type(self).status = 200
            type(self).body = json.dumps(
                {"models": [{"modelName": "drawn_humanoid_pose_estimator"}]}
            ).encode()
        self._send()


@pytest.fixture
def server():
    Handler.status, Handler.body, Handler.seen = 200, b"[]", []
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    yield url
    srv.shutdown()


def est(url):
    return TorchServePoseEstimator(url, url, "drawn_humanoid_pose_estimator", timeout=5)


def test_success_sends_multipart_data_field_to_meta_route(server):
    Handler.body = json.dumps([{"keypoints": KP}]).encode()
    r = est(server).estimate(b"\x89PNG-bytes")
    path, ctype, raw = Handler.seen[0]
    assert path == "/predictions/drawn_humanoid_pose_estimator"
    assert ctype.startswith("multipart/form-data")
    assert b'name="data"' in raw and b"\x89PNG-bytes" in raw
    assert (
        r.keypoints.shape == (17, 2) and r.scores is not None and r.scores[0] == pytest.approx(0.9)
    )


def test_two_column_keypoints_give_no_scores():
    r = parse_pose_response([{"keypoints": [[1, 2]] * 17}])
    assert r.scores is None and r.keypoints.shape == (17, 2)


def test_model_not_loaded_404(server):
    Handler.status, Handler.body = 404, b'{"code":404,"type":"ModelNotFoundException"}'
    with pytest.raises(PoseModelMissing) as e:
        est(server).estimate(b"x")
    assert e.value.status == 503


def test_server_error_500(server):
    Handler.status, Handler.body = 500, b'{"code":500}'
    with pytest.raises(PoseServiceError) as e:
        est(server).estimate(b"x")
    assert e.value.status == 502


def test_connection_refused_is_503():
    # port 9 (discard) on loopback: nothing listens
    with pytest.raises(PoseServiceUnavailable) as e:
        est("http://127.0.0.1:9").estimate(b"x")
    assert e.value.status == 503 and "not running" in e.value.message


def test_empty_list_means_no_skeleton(server):
    Handler.body = b"[]"
    with pytest.raises(NoSkeletonDetected) as e:
        est(server).estimate(b"x")
    assert e.value.status == 422


def test_two_skeletons_rejected_like_meta(server):
    Handler.body = json.dumps([{"keypoints": KP}, {"keypoints": KP}]).encode()
    with pytest.raises(MultipleSkeletons):
        est(server).estimate(b"x")


@pytest.mark.parametrize(
    "payload",
    [
        {"unexpected": 1},
        [{"nope": 1}],
        [{"keypoints": [[1, 2]] * 16}],
        [{"keypoints": [[1, 2, 3, 4]] * 17}],
        [{"keypoints": [[float("nan"), 1]] * 17}],
        "text",
    ],
)
def test_malformed_payloads(payload):
    with pytest.raises(PoseResponseError):
        parse_pose_response(payload)


def test_non_json_body_is_a_response_error(server):
    Handler.body = b"<html>oops</html>"
    with pytest.raises(PoseResponseError):
        est(server).estimate(b"x")


def test_non_loopback_host_refused_by_default():
    with pytest.raises(ValueError, match="non-local"):
        TorchServePoseEstimator("http://203.0.113.5:8080", "http://127.0.0.1:8081", "m")
    # explicit opt-in works
    TorchServePoseEstimator(
        "http://203.0.113.5:8080", "http://127.0.0.1:8081", "m", allow_remote=True
    )


def test_health_reports_model_loaded(server):
    h = est(server).health()
    assert h["reachable"] is True and h["model_loaded"] is True


def test_health_when_down():
    h = est("http://127.0.0.1:9").health()
    assert h["reachable"] is False
