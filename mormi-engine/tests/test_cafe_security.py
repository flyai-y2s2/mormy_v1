from fastapi.testclient import TestClient

from mormi_engine import api


def test_cors_does_not_allow_every_origin():
    cors = next(m for m in api.app.user_middleware if m.cls.__name__ == "CORSMiddleware")
    assert "*" not in cors.kwargs["allow_origins"]
    assert "http://localhost:8001" in cors.kwargs["allow_origins"]


def test_teacher_report_requires_configured_bearer_token(monkeypatch):
    client = TestClient(api.app)
    monkeypatch.setenv("MORMI_TEACHER_TOKEN", "teacher-secret")
    assert client.get("/cafe/report/tester").status_code == 401
    response = client.get(
        "/cafe/report/tester",
        headers={"Authorization": "Bearer teacher-secret"},
    )
    assert response.status_code == 200


def test_teacher_report_is_closed_when_token_is_not_configured(monkeypatch):
    client = TestClient(api.app)
    monkeypatch.delenv("MORMI_TEACHER_TOKEN", raising=False)
    assert client.get("/cafe/report/tester").status_code == 503
