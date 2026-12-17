"""Tests for POST /api/tutor/extract using synthetic non-identifying math images."""

from io import BytesIO
import json
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from google.genai.errors import APIError
from PIL import Image, ImageDraw, ImageFilter

from backend.core.config import Settings
from backend.dependencies import get_attempt_repository, get_tutor_service
from backend.main import create_app
from backend.services.in_memory_repository import InMemoryAttemptRepository
from backend.services.tutor_service import TutorService


def _render_math_image(lines: list[str], *, blurry: bool = False) -> bytes:
    """Generate a synthetic non-identifying mathematical image in memory."""
    img = Image.new("RGB", (600, 240), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 24
    for line in lines:
        draw.text((24, y), line, fill=(15, 15, 15))
        y += 40
    if blurry:
        img = img.filter(ImageFilter.GaussianBlur(radius=6))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _FakeModels:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.call_count = 0

    def generate_content(self, **_kwargs: Any) -> Any:
        self.call_count += 1
        return self._handler()


class _FakeClient:
    def __init__(self, models: _FakeModels) -> None:
        self.models = models


def _build_client_with_tutor_service(
    test_settings: Settings, handler
) -> tuple[TestClient, _FakeModels]:
    fake_models = _FakeModels(handler)
    service = TutorService(
        settings=test_settings,
        client_factory=lambda _api_key: _FakeClient(fake_models),
    )
    app = create_app(settings=test_settings)
    repo = InMemoryAttemptRepository()
    app.dependency_overrides[get_tutor_service] = lambda: service
    app.dependency_overrides[get_attempt_repository] = lambda: repo
    return TestClient(app), fake_models


def test_extract_clear_handwritten_quadratic(test_settings: Settings) -> None:
    payload = {
        "problemText": "Solve x^2 - 5x + 6 = 0",
        "equations": ["x^2 - 5x + 6 = 0"],
        "lines": ["x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0"],
        "uncertainSpans": [],
        "readable": True,
        "confidence": "high",
    }
    client, fake_models = _build_client_with_tutor_service(
        test_settings,
        lambda: SimpleNamespace(text=json.dumps(payload)),
    )
    image_bytes = _render_math_image(["Solve x^2 - 5x + 6 = 0", "1) (x - 2)(x - 3) = 0"])

    response = client.post(
        "/api/tutor/extract",
        files={"file": ("quadratic.png", image_bytes, "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "extracted"
    assert body["readable"] is True
    assert body["requiresConfirmation"] is True
    assert body["problemText"] == "Solve x^2 - 5x + 6 = 0"
    assert body["equations"] == ["x^2 - 5x + 6 = 0"]
    assert body["lines"] == ["x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0"]
    assert fake_models.call_count == 1
    assert "AIzaDummySecretKeyForUnitTestsOnly12345" not in response.text


def test_extract_ambiguous_mathematical_symbol(test_settings: Settings) -> None:
    payload = {
        "problemText": "Solve 2x + 3 = 11",
        "equations": ["2x + 3 = 11"],
        "lines": ["2x + 3 = 11", "2x = 14"],
        "uncertainSpans": [
            {"line": 2, "text": "14", "reason": "digit could be 14 or 19"}
        ],
        "readable": True,
        "confidence": "medium",
    }
    client, _ = _build_client_with_tutor_service(
        test_settings,
        lambda: SimpleNamespace(text=json.dumps(payload)),
    )
    image_bytes = _render_math_image(["2x + 3 = 11", "2x = 14?"])

    response = client.post(
        "/api/tutor/extract",
        files={"file": ("ambiguous.png", image_bytes, "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "extracted"
    assert body["confidence"] == "medium"
    assert len(body["uncertainSpans"]) == 1
    assert body["uncertainSpans"][0]["line"] == 2
    assert body["uncertainSpans"][0]["text"] == "14"


def test_extract_blurry_or_unreadable_photo(test_settings: Settings) -> None:
    payload = {
        "problemText": "",
        "equations": [],
        "lines": [],
        "uncertainSpans": [{"line": 1, "text": "?", "reason": "image too blurry"}],
        "readable": False,
        "confidence": "low",
    }
    client, _ = _build_client_with_tutor_service(
        test_settings,
        lambda: SimpleNamespace(text=json.dumps(payload)),
    )
    image_bytes = _render_math_image(["x^2 + 2x + 1 = 0"], blurry=True)

    response = client.post(
        "/api/tutor/extract",
        files={"file": ("blurry.png", image_bytes, "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "unreadable"
    assert body["readable"] is False
    assert body["manualEntryAllowed"] is True
    assert body["fallbackReason"] == "unreadable"


def test_extract_malformed_model_response(test_settings: Settings) -> None:
    client, fake_models = _build_client_with_tutor_service(
        test_settings,
        lambda: SimpleNamespace(text="{not-valid-json"),
    )
    image_bytes = _render_math_image(["x^2 - 4 = 0"])

    response = client.post(
        "/api/tutor/extract",
        files={"file": ("malformed.png", image_bytes, "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "unavailable"
    assert body["readable"] is False
    assert body["manualEntryAllowed"] is True
    assert body["fallbackReason"] == "malformed_response"
    assert fake_models.call_count == 1


def test_extract_gemini_quota_failure_returns_unavailable_without_retries(
    test_settings: Settings,
) -> None:
    def _raise_quota():
        raise APIError(
            429,
            {"error": {"message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}},
            None,
        )

    client, fake_models = _build_client_with_tutor_service(test_settings, _raise_quota)
    image_bytes = _render_math_image(["x^2 - 9 = 0"])

    response = client.post(
        "/api/tutor/extract",
        files={"file": ("quota.png", image_bytes, "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "unavailable"
    assert body["manualEntryAllowed"] is True
    assert body["fallbackReason"] == "quota_exceeded"
    assert fake_models.call_count == 1


def test_extract_gemini_timeout_returns_unavailable_without_retries(
    test_settings: Settings,
) -> None:
    def _raise_timeout():
        raise TimeoutError("request timed out")

    client, fake_models = _build_client_with_tutor_service(test_settings, _raise_timeout)
    image_bytes = _render_math_image(["x^2 - 16 = 0"])

    response = client.post(
        "/api/tutor/extract",
        files={"file": ("timeout.png", image_bytes, "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "unavailable"
    assert body["manualEntryAllowed"] is True
    assert body["fallbackReason"] == "timeout"
    assert fake_models.call_count == 1


def test_extract_gemini_503_capacity_error_returns_recoverable_fallback(
    test_settings: Settings,
) -> None:
    def _raise_503():
        raise APIError(
            503,
            {"error": {"message": "No capacity available", "status": "UNAVAILABLE"}},
            None,
        )

    client, fake_models = _build_client_with_tutor_service(test_settings, _raise_503)
    image_bytes = _render_math_image(["x^2 - 25 = 0"])

    response = client.post(
        "/api/tutor/extract",
        files={"file": ("outage.png", image_bytes, "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "unavailable"
    assert body["manualEntryAllowed"] is True
    assert body["readable"] is False
    assert body["problemText"] == ""
    assert body["lines"] == []
    assert body["fallbackReason"] == "service_unavailable"
    assert fake_models.call_count == 1


def test_extract_missing_api_key_returns_manual_fallback() -> None:
    settings = Settings(app_env="test", gemini_api_key="")
    service = TutorService(settings=settings)
    app = create_app(settings=settings)
    app.dependency_overrides[get_tutor_service] = lambda: service
    app.dependency_overrides[get_attempt_repository] = lambda: InMemoryAttemptRepository()
    local_client = TestClient(app)

    image_bytes = _render_math_image(["2x + 3 = 11"])
    response = local_client.post(
        "/api/tutor/extract",
        files={"file": ("no_key.png", image_bytes, "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "unavailable"
    assert body["manualEntryAllowed"] is True
    assert body["readable"] is False
    assert body["fallbackReason"] == "missing_api_key"


def test_extract_invalid_api_key_returns_manual_fallback_without_crashing(
    test_settings: Settings,
) -> None:
    def _raise_invalid_key():
        raise APIError(
            400,
            {"error": {"message": "API key not valid.", "status": "INVALID_ARGUMENT"}},
            None,
        )

    client, fake_models = _build_client_with_tutor_service(
        test_settings, _raise_invalid_key
    )
    image_bytes = _render_math_image(["2x + 3 = 11"])

    response = client.post(
        "/api/tutor/extract",
        files={"file": ("bad_key.png", image_bytes, "image/png")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "unavailable"
    assert body["manualEntryAllowed"] is True
    assert body["readable"] is False
    assert body["fallbackReason"] == "api_error"
    assert fake_models.call_count == 1
    assert "AIzaDummySecretKeyForUnitTestsOnly12345" not in response.text


def test_same_image_uses_cache_and_typed_checks_never_call_gemini(
    test_settings: Settings,
) -> None:
    payload = {
        "problemText": "Solve 2x + 3 = 11",
        "equations": ["2x + 3 = 11"],
        "lines": ["2x+3=11", "2x=14"],
        "uncertainSpans": [],
        "readable": True,
        "confidence": "high",
    }
    client, fake_models = _build_client_with_tutor_service(
        test_settings,
        lambda: SimpleNamespace(text=json.dumps(payload)),
    )
    image_bytes = _render_math_image(["2x + 3 = 11", "2x = 14"])

    first = client.post(
        "/api/tutor/extract",
        files={"file": ("eq.png", image_bytes, "image/png")},
    )
    second = client.post(
        "/api/tutor/extract",
        files={"file": ("eq.png", image_bytes, "image/png")},
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert fake_models.call_count == 1

    # Create and confirm an attempt using extracted text
    created = client.post(
        "/api/attempts",
        json={
            "mode": "private",
            "problemText": first.json()["problemText"],
            "equations": first.json()["equations"],
            "lines": first.json()["lines"],
            "fromExtraction": True,
        },
    )
    assert created.status_code == 201
    attempt_id = created.json()["id"]
    client.post(
        f"/api/attempts/{attempt_id}/confirm",
        json={
            "problemText": first.json()["problemText"],
            "equations": first.json()["equations"],
            "lines": first.json()["lines"],
        },
    )

    # Typed checks and language switches must never invoke Gemini again
    check_en = client.post(
        f"/api/attempts/{attempt_id}/check",
        json={"lines": ["2x+3=11", "2x=14"], "language": "en"},
    )
    check_hi = client.post(
        f"/api/attempts/{attempt_id}/check",
        json={"lines": ["2x+3=11", "2x=14"], "language": "hi"},
    )
    assert check_en.status_code == 200
    assert check_hi.status_code == 200
    assert fake_models.call_count == 1


def test_extract_clamps_zero_indexed_and_blank_uncertain_spans(
    test_settings: Settings,
) -> None:
    payload = {
        "problemText": "Solve 2x + 3 = 11",
        "equations": ["2x + 3 = 11"],
        "lines": ["2x+3=11", "2x=14"],
        "uncertainSpans": [
            {"line": 0, "text": "14", "reason": "smudge"},
            {"line": 1, "text": "   ", "reason": "empty"},
        ],
        "readable": True,
        "confidence": "medium",
    }
    client, _fake_models = _build_client_with_tutor_service(
        test_settings,
        lambda: SimpleNamespace(text=json.dumps(payload)),
    )
    image_bytes = _render_math_image(["2x + 3 = 11", "2x = 14"])

    response = client.post(
        "/api/tutor/extract",
        files={"file": ("eq.png", image_bytes, "image/png")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "extracted"
    assert len(body["uncertainSpans"]) == 1
    assert body["uncertainSpans"][0]["line"] == 1
    assert body["uncertainSpans"][0]["text"] == "14"


def test_extract_notebook_transcript_preserves_line_ids_and_splits_combined_newlines(
    test_settings: Settings,
) -> None:
    payload = {
        "problemText": "2x + 3 = 11",
        "equations": ["2x + 3 = 11"],
        "lines": [
            "2x + 3 = 11\n2x = 11 - 3",
            "2x = 8",
            "x = 8/2",
            "x = 4",
            "∴ x = 4",
            "x = 4",
        ],
        "uncertainSpans": [
            {"line": 2, "text": "-", "reason": "unclear minus sign"},
        ],
        "readable": True,
        "confidence": "medium",
    }
    client, _fake_models = _build_client_with_tutor_service(
        test_settings,
        lambda: SimpleNamespace(text=json.dumps(payload)),
    )
    image_bytes = _render_math_image(["2x + 3 = 11", "2x = 11 - 3", "2x = 8"])

    response = client.post(
        "/api/tutor/extract",
        files={"file": ("notebook.png", image_bytes, "image/png")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["extractionStatus"] == "extracted"
    assert body["lines"] == [
        "2x + 3 = 11",
        "2x = 11 - 3",
        "2x = 8",
        "x = 8/2",
        "x = 4",
        "∴ x = 4",
        "x = 4",
    ]
    assert len(body["lineItems"]) == 7
    assert [item["id"] for item in body["lineItems"]] == [f"line-{i}" for i in range(1, 8)]
    assert body["lineItems"][1]["uncertain"] is True
    assert "-" in body["lineItems"][1]["uncertainSymbols"]
    assert body["lineItems"][1]["reason"] == "unclear minus sign"
