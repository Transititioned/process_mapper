"""Mounting inside another FastAPI/Gradio application."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from workfriend.integrations.gradio import frame, mount
from workfriend.providers.fixture import sample_text


def test_mounted_under_a_prefix_shares_one_service(tmp_path):
    parent = FastAPI()
    svc = mount(parent, "/tools/map", tmp_path)
    c = TestClient(parent)
    p = svc.create("From a callback", sample_text())
    svc.extract(p.id, "fixture", 0)
    assert c.get(f"/tools/map/api/projects/{p.id}").json()["project"]["model"]["nodes"]
    page = c.get("/tools/map/")
    assert "frame-ancestors 'self'" in page.headers["content-security-policy"]
    assert 'src="static/js/app.js"' in page.text and c.get("/tools/map/static/js/app.js").status_code == 200
    assert c.get("/tools/map").status_code == 200  # redirects to the trailing slash


def test_frame_escapes_its_input():
    assert '"><script' not in frame('"><script>')
