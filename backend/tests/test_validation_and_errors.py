"""Tests for consistent validation, error envelopes, and log redaction."""

import logging

from fastapi.testclient import TestClient

from backend.core.config import Settings
from backend.core.logging import RedactingFilter
from backend.main import create_app


def test_validation_error_returns_standard_envelope(client: TestClient) -> None:
    response = client.post(
        "/api/attempts/attempt-1/check",
        json={"lines": [], "language": "en"},
    )

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["message"] == "Request validation failed."
    assert len(body["error"]["details"]) >= 1


def test_not_found_returns_standard_envelope(client: TestClient) -> None:
    response = client.get("/api/nonexistent-endpoint")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "NOT_FOUND"


def test_tutor_extract_rejects_non_image_upload(client: TestClient) -> None:
    response = client.post(
        "/api/tutor/extract",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )

    assert response.status_code == 415
    body = response.json()
    assert body["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_tutor_extract_rejects_empty_image(client: TestClient) -> None:
    response = client.post(
        "/api/tutor/extract",
        files={"file": ("blank.png", b"", "image/png")},
    )

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "EMPTY_UPLOAD"


def test_unexpected_exception_returns_safe_500_envelope() -> None:
    app = create_app(settings=Settings(app_env="test"))

    @app.get("/api/boom")
    async def boom() -> None:
        raise RuntimeError("sensitive internal detail")

    local_client = TestClient(app, raise_server_exceptions=False)
    response = local_client.get("/api/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert "sensitive internal detail" not in response.text


def test_redacting_filter_masks_secrets_and_student_emails() -> None:
    redactor = RedactingFilter(secret_values=("super-secret-gemini-key",))
    record = logging.LogRecord(
        name="axiomarc.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="key=super-secret-gemini-key user=student@example.com",
        args=(),
        exc_info=None,
    )

    assert redactor.filter(record) is True
    assert "super-secret-gemini-key" not in record.msg
    assert "student@example.com" not in record.msg
    assert "[REDACTED]" in record.msg
    assert "[REDACTED_EMAIL]" in record.msg
