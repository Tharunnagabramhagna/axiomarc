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


def test_settings_loads_gemini_api_key_from_env_file(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=AIzaDummyKeyFromEnvFile12345\n", encoding="utf-8")

    loaded = Settings(_env_file=env_file)
    assert loaded.has_gemini_key() is True
    assert loaded.gemini_api_key is not None
    assert loaded.gemini_api_key.get_secret_value() == "AIzaDummyKeyFromEnvFile12345"
