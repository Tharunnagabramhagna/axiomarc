"""End-to-end backend integration and regression tests for AxiomArc PS-4."""

from io import BytesIO
import json
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from google.genai.errors import APIError
from PIL import Image, ImageDraw, ImageFilter

from backend.core.config import Settings
from backend.dependencies import (
    get_app_settings,
    get_attempt_repository,
    get_tutor_service,
)
from backend.main import create_app
from backend.services.in_memory_repository import InMemoryAttemptRepository
from backend.services.tutor_service import TutorService


def _make_png(lines: list[str], *, blurry: bool = False) -> bytes:
    img = Image.new("RGB", (600, 200), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 20
    for line in lines:
        draw.text((20, y), line, fill=(10, 10, 10))
        y += 36
    if blurry:
        img = img.filter(ImageFilter.GaussianBlur(radius=6))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _MockModels:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def generate_content(self, **_kwargs: Any) -> Any:
        self.calls += 1
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _MockClient:
    def __init__(self, models: _MockModels) -> None:
        self.models = models


def _setup_e2e(
    responses: list[Any],
) -> tuple[TestClient, InMemoryAttemptRepository, _MockModels]:
    settings = Settings(
        app_env="test",
        gemini_api_key="AIzaTestIntegrationSecretKey99999",
        gemini_model="gemini-3.5-flash-lite",
        cors_origins=["http://localhost:5173"],
    )
    repo = InMemoryAttemptRepository()
    repo.register_class("class-10a", "teacher-1")
    models = _MockModels(responses)
    tutor_service = TutorService(
        settings=settings,
        client_factory=lambda _k: _MockClient(models),
    )
    app = create_app(settings=settings)
    app.dependency_overrides[get_app_settings] = lambda: settings
    app.dependency_overrides[get_attempt_repository] = lambda: repo
    app.dependency_overrides[get_tutor_service] = lambda: tutor_service
    return TestClient(app), repo, models


def test_complete_end_to_end_ps4_flow_and_teacher_analytics() -> None:
    """Photo -> Gemini -> Confirm -> Create -> SymPy -> Hint -> Correct -> Reveal -> Analytics."""
    extracted_payload = {
        "problemText": "Solve 2x + 3 = 11",
        "equations": ["2x + 3 = 11"],
        "lines": ["2x+3=11", "2x=14"],
        "uncertainSpans": [{"line": 2, "text": "14", "reason": "handwritten digit"}],
        "readable": True,
        "confidence": "medium",
    }
    client, _repo, models = _setup_e2e(
        [SimpleNamespace(text=json.dumps(extracted_payload))]
    )

    # 1. Photo upload -> Gemini extraction (ambiguous image)
    extract_resp = client.post(
        "/api/tutor/extract",
        files={"file": ("work.png", _make_png(["2x+3=11", "2x=14"]), "image/png")},
    )
    assert extract_resp.status_code == 200
    ext = extract_resp.json()
    assert ext["extractionStatus"] == "extracted"
    assert ext["requiresConfirmation"] is True
    assert len(ext["uncertainSpans"]) == 1
    assert models.calls == 1

    # 2. Create class attempt (awaiting confirmation)
    for student_id in ("student-1", "student-2", "student-3"):
        created = client.post(
            "/api/attempts",
            headers={"X-User-Id": student_id},
            json={
                "mode": "class",
                "classId": "class-10a",
                "assignmentId": "assign-quad-1",
                "problemText": ext["problemText"],
                "equations": ext["equations"],
                "lines": ext["lines"],
                "fromExtraction": True,
                "language": "en",
            },
        )
        assert created.status_code == 201
        attempt_id = created.json()["id"]
        assert created.json()["confirmationStatus"] == "awaiting_confirmation"

        # 3. Student confirmation
        confirmed = client.post(
            f"/api/attempts/{attempt_id}/confirm",
            headers={"X-User-Id": student_id},
            json={
                "problemText": "Solve 2x + 3 = 11",
                "equations": ["2x+3=11"],
                "lines": ["2x+3=11", "2x=14"],
                "language": "en",
            },
        )
        assert confirmed.status_code == 200
        assert confirmed.json()["isConfirmed"] is True

        # 4. SymPy verification -> first wrong step (SIGN_ERROR)
        check_wrong = client.post(
            f"/api/attempts/{attempt_id}/check",
            headers={"X-User-Id": student_id},
            json={"lines": ["2x+3=11", "2x=14"], "language": "en"},
        )
        assert check_wrong.status_code == 200
        cw = check_wrong.json()
        assert cw["status"] == "incorrect"
        assert cw["firstWrongLine"] == 2
        assert cw["category"] == "SIGN_ERROR"
        assert cw["hint"] == "What should you subtract from both sides?"
        assert cw["answerLocked"] is True
        assert "x = 4" not in check_wrong.text

        if student_id == "student-1":
            # 5. Hindi switch preserves progress without calling Gemini
            check_hi = client.post(
                f"/api/attempts/{attempt_id}/check",
                headers={"X-User-Id": student_id},
                json={"lines": ["2x+3=11", "2x=14"], "language": "hi"},
            )
            assert check_hi.status_code == 200
            assert check_hi.json()["attemptCount"] == 1
            assert check_hi.json()["hint"] == "दोनों पक्षों से क्या घटाना चाहिए?"

            # 6. Early reveal stays locked
            early_reveal = client.post(
                f"/api/attempts/{attempt_id}/reveal",
                headers={"X-User-Id": student_id},
            )
            assert early_reveal.status_code == 200
            assert early_reveal.json()["answerLocked"] is True
            assert early_reveal.json()["finalAnswer"] is None

            # 7. Student correction -> reverification succeeds
            corrected = client.post(
                f"/api/attempts/{attempt_id}/check",
                headers={"X-User-Id": student_id},
                json={"lines": ["2x+3=11", "2x=8"], "language": "en"},
            )
            assert corrected.status_code == 200
            assert corrected.json()["status"] == "correct"
            assert corrected.json()["attemptCount"] == 2

            # 8. Save & resume + submit
            resumed = client.get(
                f"/api/attempts/{attempt_id}",
                headers={"X-User-Id": student_id},
            )
            assert resumed.status_code == 200
            assert resumed.json()["attemptCount"] == 2

            submitted = client.post(
                f"/api/attempts/{attempt_id}/submit",
                headers={"X-User-Id": student_id},
            )
            assert submitted.status_code == 200
            assert submitted.json()["status"] == "submitted"

    # Gemini was never called again during typed checks or language switches
    assert models.calls == 1

    # 9. Teacher misconception analytics (3 distinct students -> unsuppressed)
    insights = client.get(
        "/api/classes/class-10a/insights?assignmentId=assign-quad-1",
        headers={"X-User-Id": "teacher-1", "X-User-Role": "teacher"},
    )
    assert insights.status_code == 200
    counts = {c["category"]: c for c in insights.json()["counts"]}
    assert counts["SIGN_ERROR"]["studentCount"] == 3
    assert counts["SIGN_ERROR"]["suppressed"] is False


def test_regression_quota_timeout_malformed_and_unsupported_steps() -> None:
    """Verify quota, timeout, malformed JSON, and earlier-unverified-step rule."""
    quota_err = APIError(
        429, {"error": {"message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}}, None
    )
    client, _repo, models = _setup_e2e(
        [
            quota_err,
            TimeoutError("deadline exceeded"),
            SimpleNamespace(text="not-json"),
        ]
    )

    # Quota failure -> typed fallback, no retries
    r_quota = client.post(
        "/api/tutor/extract",
        files={"file": ("q1.png", _make_png(["2x+3=11"]), "image/png")},
    )
    assert r_quota.status_code == 200
    assert r_quota.json()["extractionStatus"] == "unavailable"
    assert r_quota.json()["manualEntryAllowed"] is True
    assert r_quota.json()["fallbackReason"] == "quota_exceeded"

    # Timeout -> typed fallback, no retries
    r_timeout = client.post(
        "/api/tutor/extract",
        files={"file": ("q2.png", _make_png(["2x+5=11"]), "image/png")},
    )
    assert r_timeout.status_code == 200
    assert r_timeout.json()["extractionStatus"] == "unavailable"
    assert r_timeout.json()["fallbackReason"] == "timeout"

    # Malformed extraction -> typed fallback
    r_bad = client.post(
        "/api/tutor/extract",
        files={"file": ("q3.png", _make_png(["2x+7=11"]), "image/png")},
    )
    assert r_bad.status_code == 200
    assert r_bad.json()["fallbackReason"] == "malformed_response"
    assert models.calls == 3

    # Manual entry after fallback + unsupported step never blames later step
    created = client.post(
        "/api/attempts",
        headers={"X-User-Id": "student-1"},
        json={"mode": "private", "problemText": "sin(x) = 0"},
    )
    aid = created.json()["id"]
    client.post(
        f"/api/attempts/{aid}/confirm",
        headers={"X-User-Id": "student-1"},
        json={"problemText": "sin(x) = 0", "lines": ["sin(x)=0", "2x+3=11", "2x=14"]},
    )
    check = client.post(
        f"/api/attempts/{aid}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ["sin(x)=0", "2x+3=11", "2x=14"], "language": "en"},
    )
    assert check.status_code == 200
    assert check.json()["status"] == "unverified"
    assert check.json()["firstWrongLine"] is None


def test_regression_notebook_transcript_boxed_repeat_and_screenshot_bug() -> None:
    """Verify notebook boxed repeat doesn't inflate attempts, and screenshot bug flags line 1."""
    notebook_payload = {
        "problemText": "2x + 3 = 11",
        "equations": ["2x + 3 = 11"],
        "lines": [
            "2x + 3 = 11",
            "2x = 11 - 3",
            "2x = 8",
            "x = 8/2",
            "x = 4",
            "∴ x = 4",
            "x = 4",
        ],
        "lineItems": [
            {"id": "line-1", "lineNumber": 1, "text": "2x + 3 = 11", "uncertain": False, "uncertainSymbols": []},
            {"id": "line-2", "lineNumber": 2, "text": "2x = 11 - 3", "uncertain": False, "uncertainSymbols": []},
            {"id": "line-3", "lineNumber": 3, "text": "2x = 8", "uncertain": False, "uncertainSymbols": []},
            {"id": "line-4", "lineNumber": 4, "text": "x = 8/2", "uncertain": False, "uncertainSymbols": []},
            {"id": "line-5", "lineNumber": 5, "text": "x = 4", "uncertain": False, "uncertainSymbols": []},
            {"id": "line-6", "lineNumber": 6, "text": "∴ x = 4", "uncertain": False, "uncertainSymbols": []},
            {"id": "line-7", "lineNumber": 7, "text": "x = 4", "uncertain": False, "uncertainSymbols": []},
        ],
        "uncertainSpans": [],
        "readable": True,
        "confidence": "high",
    }
    client, _repo, models = _setup_e2e([SimpleNamespace(text=json.dumps(notebook_payload))])

    ext = client.post(
        "/api/tutor/extract",
        files={"file": ("notebook.png", _make_png(["2x+3=11", "2x=11-3"]), "image/png")},
    ).json()
    assert len(ext["lineItems"]) == 7

    created = client.post(
        "/api/attempts",
        headers={"X-User-Id": "student-1"},
        json={
            "mode": "private",
            "problemText": ext["problemText"],
            "equations": ext["equations"],
            "lines": ext["lines"],
            "fromExtraction": True,
        },
    ).json()
    aid = created["id"]
    client.post(
        f"/api/attempts/{aid}/confirm",
        headers={"X-User-Id": "student-1"},
        json={
            "problemText": ext["problemText"],
            "equations": ext["equations"],
            "lines": ext["lines"],
        },
    )

    # First check up to x = 4 -> complete_and_correct, attemptCount = 1
    first_check = client.post(
        f"/api/attempts/{aid}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ext["lines"][:5], "language": "en"},
    )
    assert first_check.status_code == 200
    assert first_check.json()["status"] == "correct"
    assert first_check.json()["outcome"] == "complete_and_correct"
    assert first_check.json()["attemptCount"] == 1

    # Adding `∴ x = 4` and boxed repeat `x = 4` does not error or count as another attempt
    with_repeat = client.post(
        f"/api/attempts/{aid}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ext["lines"], "language": "en"},
    )
    assert with_repeat.status_code == 200
    assert with_repeat.json()["status"] == "correct"
    assert with_repeat.json()["outcome"] == "complete_and_correct"
    assert with_repeat.json()["attemptCount"] == 1

    # Screenshot regression: problem `2x + 3 = 11` with `2x = 11+3`, `2x = 14`, `x = 7`
    # MUST flag line 1 instead of saying "These steps check out."
    bad_created = client.post(
        "/api/attempts",
        headers={"X-User-Id": "student-1"},
        json={"mode": "private", "problemText": "2x + 3 = 11", "equations": ["2x + 3 = 11"]},
    ).json()
    bid = bad_created["id"]
    client.post(
        f"/api/attempts/{bid}/confirm",
        headers={"X-User-Id": "student-1"},
        json={
            "problemText": "2x + 3 = 11",
            "equations": ["2x + 3 = 11"],
            "lines": ["2x = 11+3", "2x = 14", "x = 7"],
        },
    )
    bad_check = client.post(
        f"/api/attempts/{bid}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ["2x = 11+3", "2x = 14", "x = 7"], "language": "en"},
    )
    assert bad_check.status_code == 200
    bb = bad_check.json()
    assert bb["status"] == "incorrect"
    assert bb["outcome"] == "first_incorrect_line"
    assert bb["firstWrongLine"] == 1
    assert bb["category"] == "SIGN_ERROR"
    assert bb["answerLocked"] is True
    assert "x = 4" not in bad_check.text

    # Quadratic incomplete final check keeps answer locked and does not leak missing root
    q_created = client.post(
        "/api/attempts",
        headers={"X-User-Id": "student-1"},
        json={"mode": "private", "problemText": "x² − 5x + 6 = 0", "equations": ["x² − 5x + 6 = 0"]},
    ).json()
    qid = q_created["id"]
    client.post(
        f"/api/attempts/{qid}/confirm",
        headers={"X-User-Id": "student-1"},
        json={
            "problemText": "x² − 5x + 6 = 0",
            "equations": ["x² − 5x + 6 = 0"],
            "lines": ["x² − 5x + 6 = 0", "(x − 2)(x − 3) = 0", "x = 2"],
        },
    )
    q_inc = client.post(
        f"/api/attempts/{qid}/check",
        headers={"X-User-Id": "student-1"},
        json={
            "lines": ["x² − 5x + 6 = 0", "(x − 2)(x − 3) = 0", "x = 2"],
            "language": "en",
            "isFinal": True,
        },
    )
    assert q_inc.status_code == 200
    assert q_inc.json()["status"] == "incomplete"
    assert q_inc.json()["outcome"] == "incomplete_solution"
    assert q_inc.json()["answerLocked"] is True
    assert "3" not in (q_inc.json().get("hint") or "")
    assert "3" not in (q_inc.json().get("explanation") or "")
    assert models.calls == 1
