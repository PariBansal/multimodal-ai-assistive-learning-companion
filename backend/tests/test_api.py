from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import main


def test_health_reports_configured_mode_without_claiming_live_provider():
    response = TestClient(main.app).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["embeddings"] in {"hashed-lexical-offline", "openai-text-embedding-3-small"}


def test_private_routes_reject_missing_bearer_token():
    response = TestClient(main.app).get("/conversations")
    assert response.status_code == 401


def test_invalid_bearer_token_is_rejected(monkeypatch):
    monkeypatch.setattr(main, "verify_user", lambda token: (_ for _ in ()).throw(ValueError("Invalid authentication token.")))
    response = TestClient(main.app).get("/conversations", headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401


def test_student_cannot_create_a_teacher_course(monkeypatch):
    class Query:
        def select(self, *_args, **_kwargs): return self
        def eq(self, *_args, **_kwargs): return self
        def maybe_single(self): return self
        def execute(self): return SimpleNamespace(data={"role": "student"})

    class Database:
        def table(self, _name): return Query()

    monkeypatch.setattr(main, "admin_client", lambda: Database())
    main.app.dependency_overrides[main.current_user] = lambda: {"id": "student-id", "email": "student@example.test"}
    try:
        response = TestClient(main.app).post("/courses", json={"title": "Restricted", "description": "", "published": True})
        assert response.status_code == 403
    finally:
        main.app.dependency_overrides.clear()
