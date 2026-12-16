"""Shared pytest fixtures for backend unit tests."""

import pytest
from fastapi.testclient import TestClient

from backend.core.config import Settings
from backend.dependencies import get_app_settings, get_attempt_repository
from backend.main import create_app
from backend.services.in_memory_repository import InMemoryAttemptRepository


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test settings with a dummy secret key."""
    return Settings(
        app_env="test",
        database_url="sqlite:///:memory:",
        gemini_api_key="AIzaDummySecretKeyForUnitTestsOnly12345",
        gemini_model="gemini-3.5-flash-lite",
        cors_origins=["http://localhost:5173"],
    )


@pytest.fixture
def attempt_repo() -> InMemoryAttemptRepository:
    """Return a fresh in-memory AttemptRepository per test."""
    return InMemoryAttemptRepository()


@pytest.fixture
def client(
    test_settings: Settings, attempt_repo: InMemoryAttemptRepository
) -> TestClient:
    """Return a TestClient wired to isolated test settings and repository."""
    app = create_app(settings=test_settings)
    app.dependency_overrides[get_app_settings] = lambda: test_settings
    app.dependency_overrides[get_attempt_repository] = lambda: attempt_repo
    return TestClient(app)
