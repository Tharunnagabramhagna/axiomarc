"""Cross-module end-to-end integration tests wiring FastAPI, SQLAlchemy DB, SymPy, and Auth."""

from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

from backend.core.config import Settings
from backend.dependencies import get_tutor_service
from backend.main import create_app
from backend.services.tutor_service import TutorService


def _make_png(lines: list[str]) -> bytes:
    img = Image.new("RGB", (600, 200), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 20
    for line in lines:
        draw.text((20, y), line, fill=(15, 15, 15))
        y += 36
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _MockModels:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload
        self.calls = 0

    def generate_content(self, **_kwargs: Any) -> Any:
        self.calls += 1
        return SimpleNamespace(text=json.dumps(self._payload))


class _MockClient:
    def __init__(self, models: _MockModels) -> None:
        self.models = models


@pytest.fixture
def live_app(tmp_path: Path):
    db_file = tmp_path / "integration_test.db"
    settings = Settings(
        app_env="development",
        database_url=f"sqlite:///{db_file.as_posix()}",
        gemini_api_key="AIzaDummyIntegrationSecretKey12345",
        gemini_model="gemini-3.5-flash-lite",
        cors_origins=["http://localhost:5173"],
    )
    models = _MockModels(
        {
            "problemText": "Solve 2x + 3 = 11",
            "equations": ["2x + 3 = 11"],
            "lines": ["2x+3=11", "2x=14"],
            "uncertainSpans": [{"line": 2, "text": "14", "reason": "smudge"}],
            "readable": True,
            "confidence": "medium",
        }
    )
    tutor_service = TutorService(
        settings=settings,
        client_factory=lambda _k: _MockClient(models),
    )
    app = create_app(settings=settings)
    app.dependency_overrides[get_tutor_service] = lambda: tutor_service
    return app, models


def test_unauthenticated_requests_rejected_and_headers_ignored(live_app) -> None:
    app, _models = live_app
    client = TestClient(app)

    # Spoofed X-User-Id / X-User-Role headers must NOT bypass session cookie auth
    assert client.get("/api/me").status_code == 401
    assert (
        client.get(
            "/api/classes",
            headers={"X-User-Id": "1", "X-User-Role": "teacher"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/attempts",
            headers={"X-User-Id": "1"},
            json={"mode": "private", "problemText": "x + 1 = 2"},
        ).status_code
        == 401
    )


def test_full_cross_module_teacher_student_tutor_and_analytics_flow(live_app) -> None:
    app, models = live_app
    teacher_client = TestClient(app)
    s1_client = TestClient(app)
    s2_client = TestClient(app)
    s3_client = TestClient(app)

    # 1. Register & authenticate teacher (cookie-backed)
    reg_teacher = teacher_client.post(
        "/api/auth/register",
        json={
            "name": "Meera Rao",
            "email": "meera@school.edu",
            "password": "teacher-password-123",
            "role": "teacher",
        },
    )
    assert reg_teacher.status_code == 201
    assert reg_teacher.json()["role"] == "teacher"
    assert reg_teacher.json()["language"] is None

    # Set teacher preferred language
    pref_teacher = teacher_client.patch("/api/me", json={"language": "en"})
    assert pref_teacher.status_code == 200
    assert pref_teacher.json()["language"] == "en"

    # 2. Teacher creates a classroom with join code
    cls_resp = teacher_client.post(
        "/api/classes",
        json={"name": "Class 10 · Algebra"},
    )
    assert cls_resp.status_code == 201
    room = cls_resp.json()
    assert room["code"]

    # 3. Teacher creates draft assignment, edits it, then publishes it
    draft1 = teacher_client.post(
        "/api/assignments/draft",
        json={
            "id": "assign-quad-101",
            "classId": room["id"],
            "title": "Quadratics",
            "questions": ["x² − 5x + 6 = 0"],
            "published": False,
            "version": 0,
        },
    )
    assert draft1.status_code == 200
    assert draft1.json()["version"] == 1
    assert draft1.json()["published"] is False

    # 4. Register 3 students and verify student cannot access unpublished assignment
    for idx, client in enumerate((s1_client, s2_client, s3_client), start=1):
        reg = client.post(
            "/api/auth/register",
            json={
                "name": f"Student {idx}",
                "email": f"student{idx}@school.edu",
                "password": "student-password-123",
                "role": "student",
            },
        )
        assert reg.status_code == 201
        assert client.patch("/api/me", json={"language": "en"}).status_code == 200

        # Invalid join code returns 404
        bad_join = client.post("/api/classes/join", json={"code": "BADCODE"})
        assert bad_join.status_code == 404

        # Valid join code enrolls student without exposing teacher code
        joined = client.post("/api/classes/join", json={"code": room["code"]})
        assert joined.status_code == 200
        assert joined.json()["code"] is None

    # Unpublished assignment task must be denied
    assert (
        s1_client.post("/api/attempts/task", json={"task": "assign-quad-101:0"}).status_code
        == 403
    )

    # 5. Teacher publishes assignment
    pub = teacher_client.post(
        "/api/assignments/assign-quad-101/publish",
        json={"version": 1},
    )
    assert pub.status_code == 200
    assert pub.json()["published"] is True
    assert pub.json()["version"] == 2

    # 6. Students open assignment task and make Unicode quadratic factoring error
    wrong_lines = [
        "x² − 5x + 6 = 0",
        "x² − 2x − 3x + 6 = 0",
        "x(x − 2) − 3(x + 2) = 0",
    ]
    for idx, client in enumerate((s1_client, s2_client, s3_client), start=1):
        opened = client.post(
            "/api/attempts/task",
            json={"task": "assign-quad-101:0"},
        )
        assert opened.status_code == 200
        attempt_id = opened.json()["id"]
        assert opened.json()["isConfirmed"] is True

        check1 = client.post(
            f"/api/attempts/{attempt_id}/check",
            json={"lines": wrong_lines, "language": "en"},
        )
        assert check1.status_code == 200
        c1 = check1.json()
        assert c1["status"] == "incorrect"
        assert c1["firstWrongLine"] == 3
        assert c1["answerLocked"] is True

        # After 2 students -> teacher insights must show suppressed (< 3)
        if idx == 2:
            sup_insights = teacher_client.get(
                f"/api/classes/{room['id']}/insights?assignmentId=assign-quad-101"
            )
            assert sup_insights.status_code == 200
            counts = {c["category"]: c for c in sup_insights.json()["counts"]}
            assert counts[c1["category"]]["suppressed"] is True
            assert counts[c1["category"]]["studentCount"] == 0

    # After 3 distinct students -> unsuppressed count = 3
    full_insights = teacher_client.get(
        f"/api/classes/{room['id']}/insights?assignmentId=assign-quad-101&language=hi"
    )
    assert full_insights.status_code == 200
    full_counts = {c["category"]: c for c in full_insights.json()["counts"]}
    cat = list(full_counts.keys())[0]
    assert full_counts[cat]["suppressed"] is False
    assert full_counts[cat]["studentCount"] == 3

    # 7. Student 1 completes 3 attempts / hint ladder, reveals answer, fixes, and submits
    s1_hist_class = s1_client.get("/api/history?mode=class").json()["items"]
    assert len(s1_hist_class) == 1
    s1_attempt_id = s1_hist_class[0]["id"]

    # Attempt 2 & 3 (distinct wrong variations)
    s1_client.post(
        f"/api/attempts/{s1_attempt_id}/check",
        json={"lines": ["x² − 5x + 6 = 0", "x(x − 2) − 3(x + 1) = 0"], "language": "en"},
    )
    s1_client.post(
        f"/api/attempts/{s1_attempt_id}/check",
        json={"lines": ["x² − 5x + 6 = 0", "x(x − 2) + 3(x − 2) = 0"], "language": "hi"},
    )
    reveal = s1_client.post(f"/api/attempts/{s1_attempt_id}/reveal")
    assert reveal.status_code == 200
    assert reveal.json()["answerLocked"] is False
    assert reveal.json()["finalAnswer"] == "x = 2, 3"

    fixed = s1_client.post(
        f"/api/attempts/{s1_attempt_id}/check",
        json={
            "lines": [
                "x² − 5x + 6 = 0",
                "x² − 2x − 3x + 6 = 0",
                "x(x − 2) − 3(x − 2) = 0",
            ],
            "language": "en",
        },
    )
    assert fixed.status_code == 200
    assert fixed.json()["status"] == "correct"

    submitted = s1_client.post(f"/api/attempts/{s1_attempt_id}/submit")
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "submitted"

    # 8. Student 1 uploads photo -> OCR extraction -> Private Practice attempt (isolated from class)
    extract_resp = s1_client.post(
        "/api/tutor/extract",
        files={"file": ("note.png", _make_png(["2x+3=11", "2x=14"]), "image/png")},
    )
    assert extract_resp.status_code == 200
    assert extract_resp.json()["extractionStatus"] == "extracted"
    assert models.calls == 1

    priv = s1_client.post(
        "/api/attempts",
        json={
            "mode": "private",
            "problemText": "2x+3=11",
            "equations": ["2x+3=11"],
            "lines": ["2x+3=11", "2x=14"],
            "fromExtraction": True,
        },
    )
    assert priv.status_code == 201
    priv_id = priv.json()["id"]
    assert (
        s1_client.post(
            f"/api/attempts/{priv_id}/confirm",
            json={
                "problemText": "2x+3=11",
                "equations": ["2x+3=11"],
                "lines": ["2x+3=11", "2x=14"],
            },
        ).status_code
        == 200
    )
    priv_check = s1_client.post(
        f"/api/attempts/{priv_id}/check",
        json={"lines": ["2x+3=11", "2x=14"], "language": "en"},
    )
    assert priv_check.status_code == 200
    assert priv_check.json()["category"] == "SIGN_ERROR"

    # Private practice appears ONLY in private history, NOT class history, and teacher cannot access it
    assert len(s1_client.get("/api/history?mode=private").json()["items"]) == 1
    assert len(s1_client.get("/api/history?mode=class").json()["items"]) == 1
    assert teacher_client.get(f"/api/attempts/{priv_id}").status_code == 403

    # Logout invalidates cookie
    assert s1_client.post("/api/auth/logout").status_code == 204
    assert s1_client.get("/api/me").status_code == 401

    # Re-login works with the persisted scrypt password hash
    relogin = s1_client.post(
        "/api/auth/login",
        json={"email": "student1@school.edu", "password": "student-password-123"},
    )
    assert relogin.status_code == 200
    assert relogin.json()["name"] == "Student 1"


def test_neon_postgres_url_normalization() -> None:
    from database.connection import normalize_database_url

    neon_url = "postgresql://user:pass@ep-cool-sky.us-east-2.aws.neon.tech/neondb?sslmode=require"
    assert normalize_database_url(neon_url).startswith("postgresql+psycopg://")

    legacy_url = "postgres://user:pass@ep-cool-sky.us-east-2.aws.neon.tech/neondb?sslmode=require"
    assert normalize_database_url(legacy_url).startswith("postgresql+psycopg://")

    settings = Settings(app_env="production", database_url=neon_url)
    assert settings.resolved_database_url("sqlite:///fallback.db").startswith(
        "postgresql+psycopg://"
    )
