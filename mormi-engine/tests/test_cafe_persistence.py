from fastapi.testclient import TestClient

from mormi_engine import api
from mormi_engine.repository import MemoryRepository


def test_cafe_session_continues_from_repository(monkeypatch):
    repo = MemoryRepository()
    monkeypatch.setattr(api, "CAFE_REPOSITORY", repo)
    monkeypatch.setenv("MORMI_MOCK", "1")
    client = TestClient(api.app)

    started = client.post("/cafe/start", json={"learnerId": "kid", "name": "하늘"})
    session_id = started.json()["sessionId"]
    api.CAFE_SESSIONS.clear()

    continued = client.post("/cafe/turn", json={"sessionId": session_id, "stage": "line"})

    assert continued.status_code == 200
    assert continued.json().get("error") is None


def test_cafe_session_continues_from_client_state_when_serverless_session_is_missing(monkeypatch):
    repo = MemoryRepository()
    monkeypatch.setattr(api, "CAFE_REPOSITORY", repo)
    monkeypatch.setenv("MORMI_MOCK", "1")
    client = TestClient(api.app)

    started = client.post("/cafe/start", json={"learnerId": "kid", "name": "test"})
    body = started.json()
    repo.sessions.clear()

    continued = client.post("/cafe/turn", json={
        "sessionId": body["sessionId"], "state": body["state"], "stage": "line",
    })

    assert continued.status_code == 200
    assert "state" in continued.json()


def test_missing_cafe_session_returns_stable_expiry_error(monkeypatch):
    monkeypatch.setattr(api, "CAFE_REPOSITORY", MemoryRepository())
    client = TestClient(api.app)

    response = client.post("/cafe/turn", json={"sessionId": "expired"})

    assert response.status_code == 404
    assert response.json()["detail"] == {
        "code": "session_expired",
        "message": "세션이 끝났어요. 이름부터 다시 시작해 주세요.",
    }


def test_health_reports_configuration_without_secret_values(monkeypatch):
    monkeypatch.setattr(api, "CAFE_REPOSITORY", MemoryRepository())
    monkeypatch.setenv("ANTHROPIC_API_KEY", "never-return-this")
    monkeypatch.setenv("MORMI_TEACHER_TOKEN", "never-return-this-either")
    client = TestClient(api.app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "storage": "memory",
        "llmConfigured": True,
        "teacherAccessConfigured": True,
    }
    assert "never-return-this" not in response.text
