"""HTTP, persistence, import/export and the no-API-key path."""
import json

from workfriend.providers.fixture import sample_text


def new(client, provider="fixture"):
    b = client.post("/api/projects", json={"name": "Demo", "text": sample_text()}).json()
    pid = b["project"]["id"]
    return pid, client.post(f"/api/projects/{pid}/extract", json={"provider": provider, "base_revision": 0}).json()


def test_no_key_is_reported_not_faked(client):
    ai = next(p for p in client.get("/api/info").json()["providers"] if p["id"] == "anthropic")
    assert not ai["ready"] and "Not configured" in ai["detail"]
    pid = client.post("/api/projects", json={"name": "x", "text": "Sales checks the order."}).json()["project"]["id"]
    r = client.post(f"/api/projects/{pid}/extract", json={"provider": "anthropic"})
    assert r.status_code == 422 and "Not configured" in r.json()["detail"]
    assert client.get(f"/api/projects/{pid}").json()["project"]["model"]["nodes"] == []


def test_key_never_reaches_the_browser(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret-value")
    pid, _ = new(client)
    for path in ("/api/info", f"/api/projects/{pid}", f"/api/projects/{pid}/export.json"):
        assert "sk-secret" not in client.get(path).text


def test_view_and_process_are_saved_separately(client, tmp_path):
    pid, b = new(client)
    v = client.post(f"/api/projects/{pid}/preset", json={"preset": "operational"}).json()
    v.update(collapsed_roles=["finance"], viewport={"x": 5, "y": 6, "k": 0.7})
    assert client.put(f"/api/projects/{pid}/view", json=v).status_code == 204
    from fastapi.testclient import TestClient
    from workfriend.api import create_app
    again = TestClient(create_app(tmp_path)).get(f"/api/projects/{pid}").json()  # a fresh server on the same folder
    assert again["view"] == v and again["project"] == b["project"]
    assert "collapsed_roles" not in (tmp_path / pid / "project.json").read_text()


def test_export_import_round_trip(client):
    pid, b = new(client)
    data = client.get(f"/api/projects/{pid}/export.json").json()
    copy = client.post("/api/import", json=data).json()["project"]
    assert copy["id"] != pid and copy["model"] == b["project"]["model"] and copy["questions"] == b["project"]["questions"]


def test_bad_imports(client):
    pid, _ = new(client)
    good = client.get(f"/api/projects/{pid}/export.json").json()
    broken = json.loads(json.dumps(good))
    broken["project"]["model"]["edges"][0]["target"] = "ghost"
    for bad in ({}, {"format": "other"}, {"format": good["format"], "project": {}}, broken):
        r = client.post("/api/import", json=bad)
        assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    evil = json.loads(json.dumps(good))
    evil["project"]["id"] = "../../evil"
    assert client.post("/api/import", json=evil).status_code == 422


def test_errors(client):
    assert client.get("/api/projects/none").status_code == 404
    assert client.get("/api/projects/..%2f..%2fetc").status_code == 404
    assert client.post("/api/projects", json={"name": "x", "text": "   "}).status_code == 422
    pid, b = new(client)
    stale = client.post(f"/api/projects/{pid}/commands", json={"base_revision": 0, "commands": [{"op": "rename_project", "name": "y"}]})
    assert stale.status_code == 409
    assert client.post(f"/api/projects/{pid}/commands", json={"commands": [{"op": "drop_everything"}]}).status_code == 422
    r = client.post(f"/api/projects/{pid}/clarify", json={"base_revision": 1, "answers": [{"question_id": "q-no-stock", "action": "answer", "text": " "}]})
    assert r.status_code == 422 and client.get(f"/api/projects/{pid}").json()["project"]["revision"] == 1


def test_foreign_host_is_refused(client):
    assert client.get("/api/projects", headers={"host": "evil.example"}).status_code == 400


def test_damaged_file_is_reported_and_left_alone(client, tmp_path):
    pid, _ = new(client)
    f = tmp_path / pid / "project.json"
    f.write_text("{ not json")
    assert client.get(f"/api/projects/{pid}").status_code == 422
    assert client.get("/api/projects").json()[0]["damaged"] and f.read_text() == "{ not json"


def test_undo_over_http(client):
    pid, b = new(client)
    r = client.post(f"/api/projects/{pid}/commands", json={"base_revision": 1, "commands": [{"op": "delete_node", "id": "fulfil-order"}]}).json()
    assert len(r["project"]["model"]["nodes"]) < len(b["project"]["model"]["nodes"])
    u = client.post(f"/api/projects/{pid}/undo", json={"base_revision": 2}).json()
    assert u["project"]["model"] == b["project"]["model"]


def test_scripts_are_served_as_scripts_whatever_the_machine_says(tmp_path):
    """On some Windows machines the registry maps .js to text/plain, which leaves a blank page."""
    import mimetypes

    from fastapi.testclient import TestClient

    from workfriend.api import create_app
    mimetypes.add_type("text/plain", ".js")
    r = TestClient(create_app(tmp_path)).get("/static/js/app.js")
    assert r.headers["content-type"].startswith("text/javascript")
