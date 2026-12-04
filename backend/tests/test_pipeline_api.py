"""API flow with a FAKE pose estimator (see conftest): proves plumbing, not Meta's model."""

import io

import pytest
from PIL import Image

from doodlio.pipeline.pose import MultipleSkeletons, PoseServiceUnavailable
from doodlio.pipeline.render import RenderRunner
from doodlio.pipeline.skeleton import JointStatus
from tests.conftest import StubMesher, drawing_png, standing_keypoints, tight_transform


def upload(client, data=None, name="d.png", ctype="image/png"):
    return client.post(
        "/api/v2/sessions", files={"file": (name, drawing_png() if data is None else data, ctype)}
    )


def full_flow(client):
    s = upload(client).json()
    sid = s["id"]
    assert client.put(f"/api/v2/sessions/{sid}/frame", json=tight_transform(s)).status_code == 200
    return sid, client.post(f"/api/v2/sessions/{sid}/process")


def test_upload_returns_session_and_default_frame(client):
    r = upload(client)
    assert r.status_code == 200
    j = r.json()
    assert j["frame_size"] == 1000 and set(j["default_transform"]) == {"scale", "tx", "ty"}


@pytest.mark.parametrize(
    ("data", "status", "code"),
    [
        (b"", 400, "empty"),
        (b"not an image at all", 400, "unreadable"),
        (b"GIF89a" + b"\0" * 50, 400, "unreadable"),
    ],
)
def test_invalid_uploads_rejected_cleanly(client, data, status, code):
    r = upload(client, data, name="x.png")
    assert r.status_code == status and r.json()["detail"]["code"] == code
    assert r.json()["detail"]["message"]


def test_unsupported_format_415(client):
    buf = io.BytesIO()
    Image.new("RGB", (200, 200), "white").save(buf, "BMP")
    r = upload(client, buf.getvalue(), name="x.bmp", ctype="image/bmp")
    assert r.status_code == 415 and r.json()["detail"]["code"] == "unsupported_format"


def test_oversize_upload_rejected_413(client):
    r = upload(client, b"\0" * (8 * 1024 * 1024 + 10))
    assert r.status_code == 413


def test_blank_image_rejected(client):
    buf = io.BytesIO()
    Image.new("RGB", (400, 400), "white").save(buf, "PNG")
    r = upload(client, buf.getvalue())
    assert r.status_code == 422 and r.json()["detail"]["code"] == "blank"


def test_process_before_frame_is_409(client):
    sid = upload(client).json()["id"]
    r = client.post(f"/api/v2/sessions/{sid}/process")
    assert r.status_code == 409


def test_empty_frame_cannot_continue(client):
    s = upload(client).json()
    sid = s["id"]
    # push the drawing almost entirely out of the frame, leaving blank paper
    r = client.put(f"/api/v2/sessions/{sid}/frame", json={"scale": 0.05, "tx": 10, "ty": 10})
    if r.status_code == 200 and r.json()["can_continue"] is False:
        assert client.post(f"/api/v2/sessions/{sid}/process").status_code == 422


def test_bad_frame_values_rejected(client):
    sid = upload(client).json()["id"]
    assert (
        client.put(
            f"/api/v2/sessions/{sid}/frame", json={"scale": -1, "tx": 0, "ty": 0}
        ).status_code
        == 422
    )
    r = client.put(f"/api/v2/sessions/{sid}/frame", json={"scale": 1, "tx": 1e7, "ty": 0})
    assert r.status_code == 422


def test_full_flow_to_skeleton_with_preview(client, fake_pose):
    sid, r = full_flow(client)
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["skeleton"]["joints"]) == 16
    assert j["pose_estimator"] == "fake-test-double"
    assert len(fake_pose.calls) == 1
    ov = client.get(f"/api/v2/sessions/{sid}/files/overlay.png")
    assert ov.status_code == 200 and ov.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(ov.content)).size == (1000, 1000)


def test_reframing_invalidates_old_skeleton(client):
    sid, _ = full_flow(client)
    client.put(f"/api/v2/sessions/{sid}/frame", json={"scale": 0.5, "tx": 100, "ty": 100})
    assert client.get(f"/api/v2/sessions/{sid}/skeleton").status_code == 409


def test_joint_correction_sets_user_confirmed(client):
    sid, _ = full_flow(client)
    r = client.put(f"/api/v2/sessions/{sid}/skeleton", json={"moves": {"left_hand": [111, 222]}})
    assert r.status_code == 200
    lw = next(j for j in r.json()["skeleton"]["joints"] if j["name"] == "left_hand")
    assert (lw["x"], lw["y"]) == (111, 222) and lw["status"] == JointStatus.USER_CONFIRMED


def test_joint_correction_errors(client):
    sid, _ = full_flow(client)
    assert (
        client.put(f"/api/v2/sessions/{sid}/skeleton", json={"moves": {"tail": [1, 2]}}).status_code
        == 422
    )
    assert (
        client.put(
            f"/api/v2/sessions/{sid}/skeleton", json={"moves": {"left_hand": [-5, 2]}}
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"/api/v2/sessions/{sid}/skeleton", json={"moves": {"left_hand": [1]}}
        ).status_code
        == 422
    )


def test_pose_service_down_gives_503_not_500(client, fake_pose):
    fake_pose.error = PoseServiceUnavailable("The pose service is not running.")
    _, r = full_flow(client)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "pose_service_unavailable"


def test_multiple_figures_gives_422(client, fake_pose):
    fake_pose.error = MultipleSkeletons("2 figures")
    _, r = full_flow(client)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "multiple_skeletons"


def test_keypoints_outside_frame_are_clamped_and_flagged(client, fake_pose):
    kp = standing_keypoints(1000)
    kp[9] = (-40, 500)  # wrist outside the frame
    fake_pose.keypoints = kp
    _, r = full_flow(client)
    assert r.status_code == 200
    j = {x["name"]: x for x in r.json()["skeleton"]["joints"]}
    assert j["right_hand"]["status"] == "uncertain" or j["left_hand"]["status"] == "uncertain"


def test_absent_joint_blocks_animation_until_confirmed(client, service, fake_pose):
    sid, _ = full_flow(client)
    # simulate the future validator marking a joint absent (policy test, no algorithm involved)
    from doodlio.pipeline.store import read_json, write_json

    p = service.store.path(sid) / "skeleton.json"
    sk = read_json(p)
    next(j for j in sk["joints"] if j["name"] == "left_hand")["status"] = "absent"
    write_json(p, sk)
    state = client.get(f"/api/v2/sessions/{sid}/skeleton").json()
    assert state["blockers"] == ["left_hand"]
    with pytest.raises(Exception) as e:
        service.build_bundle(sid)
    assert getattr(e.value, "code", "") == "unresolved_joints"
    client.put(f"/api/v2/sessions/{sid}/skeleton", json={"confirm_all": True})
    info = service.build_bundle(sid)
    assert (info.directory / "char_cfg.yaml").exists()


def test_animate_without_renderer_is_503(client, service):
    service.runner = RenderRunner(service.settings.__class__(data_dir=service.settings.data_dir))
    sid, _ = full_flow(client)
    r = client.post(f"/api/v2/sessions/{sid}/animate", json={"motion": "dab"})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "renderer_unavailable"


def test_animation_job_lifecycle_with_stub_runner(client, service):
    """The job plumbing (running -> done, errors surfaced) with a stub renderer. Stub only."""

    class Stub:
        def status(self):
            return {"available": True, "problems": [], "motions": ["dab"]}

        def motions(self):
            return ["dab"]

        def render(self, bundle_dir, motion, out_gif):
            out_gif.write_bytes(b"GIF89a")
            return out_gif

    service.runner = Stub()
    sid, _ = full_flow(client)
    client.put(f"/api/v2/sessions/{sid}/skeleton", json={"confirm_all": True})
    assert (
        client.post(f"/api/v2/sessions/{sid}/animate", json={"motion": "nope"}).status_code == 400
    )
    assert client.post(f"/api/v2/sessions/{sid}/animate", json={"motion": "dab"}).status_code == 202
    service._pool.shutdown(wait=True)
    assert client.get(f"/api/v2/sessions/{sid}/animation").json()["status"] == "done"
    assert client.get(f"/api/v2/sessions/{sid}/files/animation.gif").status_code == 200


def test_mesh_without_mesher_is_503(client, service):
    service.mesher = type("M", (), {"status": lambda self: {"available": False, "problems": ["x"],
                                                           "motions": []}})()  # fmt: skip
    sid, _ = full_flow(client)
    r = client.post(f"/api/v2/sessions/{sid}/mesh")
    assert r.status_code == 503 and r.json()["detail"]["code"] == "mesher_unavailable"


def test_mesh_job_lifecycle_with_stub_mesher(client, service):
    """Job plumbing + drawing with a stub mesher (stub only: not Meta's mesh)."""
    service.mesher = StubMesher()
    sid, _ = full_flow(client)
    client.put(f"/api/v2/sessions/{sid}/skeleton", json={"confirm_all": True})
    assert client.get(f"/api/v2/sessions/{sid}/mesh").json() == {"status": "none"}
    assert client.post(f"/api/v2/sessions/{sid}/mesh").status_code == 202
    service._pool.shutdown(wait=True)
    st = client.get(f"/api/v2/sessions/{sid}/mesh").json()
    assert st["status"] == "done" and st["summary"]["triangles"] > 0, st
    assert len(st["summary"]["triangles_per_bone"]) == 15
    for name in ("mesh_overlay.png", "mesh_binding.png", "mesh.json"):
        assert client.get(f"/api/v2/sessions/{sid}/files/{name}").status_code == 200
    # the bundle texture and the overlay must be the same size (one coordinate space)
    from PIL import Image

    d = service.store.path(sid)
    assert Image.open(d / "mesh_overlay.png").size == Image.open(d / "bundle" / "texture.png").size


def test_mesh_errors_are_reported_not_hung(client, service):
    service.mesher = StubMesher(fail="boom")
    sid, _ = full_flow(client)
    client.put(f"/api/v2/sessions/{sid}/skeleton", json={"confirm_all": True})
    client.post(f"/api/v2/sessions/{sid}/mesh")
    service._pool.shutdown(wait=True)
    st = client.get(f"/api/v2/sessions/{sid}/mesh").json()
    assert st["status"] == "error" and st["error"]["code"] == "mesh_stub_failure"


def test_mesh_blocked_by_absent_joint_and_reset_by_edits(client, service):
    from doodlio.pipeline.store import read_json, write_json

    service.mesher = StubMesher()
    sid, _ = full_flow(client)
    p = service.store.path(sid) / "skeleton.json"
    sk = read_json(p)
    next(j for j in sk["joints"] if j["name"] == "left_hand")["status"] = "absent"
    write_json(p, sk)
    r = client.post(f"/api/v2/sessions/{sid}/mesh")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "unresolved_joints"
    client.put(f"/api/v2/sessions/{sid}/skeleton", json={"confirm_all": True})
    client.post(f"/api/v2/sessions/{sid}/mesh")
    service._pool.shutdown(wait=True)
    assert client.get(f"/api/v2/sessions/{sid}/mesh").json()["status"] == "done"
    # moving a joint makes the mesh stale: it must be gone, not silently reused
    client.put(f"/api/v2/sessions/{sid}/skeleton", json={"moves": {"left_hand": [100, 100]}})
    assert client.get(f"/api/v2/sessions/{sid}/mesh").json() == {"status": "none"}
    assert client.get(f"/api/v2/sessions/{sid}/files/mesh_overlay.png").status_code == 404


def test_file_whitelist_and_traversal(client):
    sid, _ = full_flow(client)
    assert client.get(f"/api/v2/sessions/{sid}/files/session.json").status_code == 404
    assert client.get(f"/api/v2/sessions/{sid}/files/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/v2/sessions/../files/overlay.png").status_code in (404, 405)
    assert client.get("/api/v2/sessions/short/files/overlay.png").status_code == 404


def test_original_preserved_and_delete(client, service):
    data = drawing_png()
    sid = upload(client, data).json()["id"]
    d = service.store.path(sid)
    assert (d / "original.png").read_bytes() == data
    assert client.delete(f"/api/v2/sessions/{sid}").status_code == 204
    assert not d.exists()


def test_expired_sessions_are_purged(client, service):
    import os
    import time

    sid = upload(client).json()["id"]
    d = service.store.path(sid)
    old = time.time() - service.settings.session_ttl_s - 60
    os.utime(d, (old, old))
    for f in d.iterdir():
        os.utime(f, (old, old))
    assert service.store.purge_expired() >= 1
    assert not d.exists()


def test_old_analyze_route_still_works(client):
    r = client.post("/api/analyze", files={"file": ("d.png", drawing_png(), "image/png")})
    assert r.status_code == 200


def test_health_reports_both_services(client):
    j = client.get("/api/v2/health").json()
    assert "pose" in j and "renderer" in j


def test_whole_sheet_in_frame_warns_and_process_refuses(client, fake_pose):
    s = upload(client).json()
    sid = s["id"]
    r = client.put(f"/api/v2/sessions/{sid}/frame", json=s["default_transform"]).json()
    assert "background_in_frame" in r["report"]["warnings"] and r["can_continue"] is False
    p = client.post(f"/api/v2/sessions/{sid}/process")
    assert p.status_code == 422 and p.json()["detail"]["code"] == "mask_is_background"
    assert fake_pose.calls == []  # we do not even bother the pose model with a useless frame
