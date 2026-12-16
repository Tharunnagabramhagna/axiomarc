"""Tests for GET /api/health and secret isolation."""

from fastapi.testclient import TestClient

from backend.core.config import Settings
from backend.dependencies import get_app_settings
from backend.main import create_app


def test_health_returns_ok_and_hides_api_key(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "status": "ok",
        "service": "axiomarc-backend",
        "environment": "test",
        "geminiConfigured": True,
        "geminiModel": "gemini-3.5-flash-lite",
    }
    assert "AIzaDummySecretKeyForUnitTestsOnly12345" not in response.text


def test_health_reports_unconfigured_when_gemini_key_missing() -> None:
    settings = Settings(app_env="test", gemini_api_key="")
    app = create_app(settings=settings)
    app.dependency_overrides[get_app_settings] = lambda: settings
    local_client = TestClient(app)

    response = local_client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["geminiConfigured"] is False
