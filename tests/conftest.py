import pytest
from fastapi.testclient import TestClient

from workfriend.api import create_app
from workfriend.providers.fixture import sample_text
from workfriend.service import Answer, Service
from workfriend.storage import Store


@pytest.fixture
def svc(tmp_path):
    return Service(Store(tmp_path))


@pytest.fixture
def draft(svc):
    """Sample extracted, nothing answered."""
    p = svc.create("Demo", sample_text())
    return svc.extract(p.id, "fixture", 0)[0]


@pytest.fixture
def full(svc, draft):
    """Both clarification rounds answered with the prepared answers."""
    p = draft
    for _ in range(2):
        p, _, warning = svc.clarify(p.id, [Answer(question_id=q.id, action="answer", text=q.options[0])
                                           for q in p.questions if q.status == "open"], p.revision)
        assert warning is None
    return p


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "WORKFRIEND_USE_ANT_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    return TestClient(create_app(tmp_path))
