"""Tests for request_id idempotency, grounded Gemini hints, and class join error semantics."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.core.config import Settings
from backend.dependencies import get_session_factory, get_tutor_service
from backend.main import create_app
from backend.schemas.attempts import (
    AttemptCheckRequest,
    AttemptConfirmRequest,
    AttemptCreateRequest,
)
from backend.services.attempt_service import AttemptService
from backend.services.database_repository import DatabaseAttemptRepository
from backend.services.tutor_service import TutorService, _contains_leaked_answer
from database.connection import normalize_database_url
from database.models import Membership, StepCheck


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


def test_request_id_idempotency_and_conflict_on_sqlite_db(tmp_path: Path) -> None:
    db_file = tmp_path / "idempotency.db"
    settings = Settings(
        app_env="development",
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
    )
    app = create_app(settings=settings)
    client = TestClient(app)

    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Aarav",
            "email": "aarav.idem@school.edu",
            "password": "password-1234",
            "role": "student",
        },
    )
    assert reg.status_code == 201

    created = client.post(
        "/api/attempts",
        json={
            "mode": "private",
            "problemText": "2x+3=11",
            "equations": ["2x+3=11"],
            "lines": ["2x+3=11", "2x=14"],
        },
    )
    assert created.status_code == 201
    attempt_id = created.json()["id"]
    assert (
        client.post(
            f"/api/attempts/{attempt_id}/confirm",
            json={
                "problemText": "2x+3=11",
                "equations": ["2x+3=11"],
                "lines": ["2x+3=11", "2x=14"],
            },
        ).status_code
        == 200
    )

    req_id = "550e8400-e29b-41d4-a716-446655440000"
    payload = {
        "request_id": req_id,
        "lines": ["2x+3=11", "2x=14"],
        "language": "en",
    }

    first = client.post(f"/api/attempts/{attempt_id}/check", json=payload)
    assert first.status_code == 200
    b1 = first.json()
    assert b1["status"] == "incorrect"
    assert b1["firstWrongLine"] == 2
    assert b1["category"] == "SIGN_ERROR"
    assert b1["hint"] == "What should you subtract from both sides?"
    assert b1["answerLocked"] is True
    assert b1["verification"] == "symbolic"
    assert b1["attemptCount"] == 1

    # Duplicate retry with same request_id + same payload returns stored result & does not increment
    retry = client.post(f"/api/attempts/{attempt_id}/check", json=payload)
    assert retry.status_code == 200
    assert retry.json() == b1

    # Same request_id with different payload must produce 409 REQUEST_ID_CONFLICT
    conflict = client.post(
        f"/api/attempts/{attempt_id}/check",
        json={
            "request_id": req_id,
            "lines": ["2x+3=11", "2x=9"],
            "language": "en",
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "REQUEST_ID_CONFLICT"

    # Only 1 StepCheck row exists in SQLite for this request_id
    sf = get_session_factory(settings)
    with sf() as db:
        count = db.scalar(select(func.count(StepCheck.id)))
        assert count == 1


def test_class_join_role_enforcement_normalization_and_duplicate_prevention(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "join_flow.db"
    settings = Settings(
        app_env="development",
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
    )
    app = create_app(settings=settings)
    teacher = TestClient(app)
    student = TestClient(app)

    assert (
        teacher.post(
            "/api/auth/register",
            json={
                "name": "Raju",
                "email": "raju@school.edu",
                "password": "teacher-password-1",
                "role": "teacher",
            },
        ).status_code
        == 201
    )
    assert teacher.patch("/api/me", json={"language": "en"}).status_code == 200

    cls = teacher.post("/api/classes", json={"name": "Maths"})
    assert cls.status_code == 201
    room = cls.json()
    assert room["studentCount"] == 0
    join_code = room["code"]

    # Teacher attempting to join a class gets 403 ROLE_FORBIDDEN
    teacher_join = teacher.post("/api/classes/join", json={"code": join_code})
    assert teacher_join.status_code == 403
    assert teacher_join.json()["error"]["code"] == "ROLE_FORBIDDEN"

    # Unauthenticated join gets 401 UNAUTHORIZED
    anon = TestClient(app)
    assert anon.post("/api/classes/join", json={"code": join_code}).status_code == 401

    assert (
        student.post(
            "/api/auth/register",
            json={
                "name": "Satrasala Tharun",
                "email": "tharun@school.edu",
                "password": "student-password-1",
                "role": "student",
            },
        ).status_code
        == 201
    )
    assert student.patch("/api/me", json={"language": "en"}).status_code == 200

    # Student joining with invalid code gets 404 CLASS_CODE_NOT_FOUND
    invalid = student.post("/api/classes/join", json={"code": "INVALID9"})
    assert invalid.status_code == 404
    assert invalid.json()["error"]["code"] == "CLASS_CODE_NOT_FOUND"

    # Whitespace + lowercase join code works cleanly
    joined = student.post(
        "/api/classes/join", json={"code": f"  {join_code.lower()}  "}
    )
    assert joined.status_code == 200
    assert joined.json()["name"] == "Maths"
    assert joined.json()["code"] is None

    # Duplicate join returns 409 ALREADY_ENROLLED and prevents duplicate Membership rows
    dup = student.post("/api/classes/join", json={"code": join_code})
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "ALREADY_ENROLLED"

    # Teacher sees studentCount == 1
    teacher_rooms = teacher.get("/api/classes").json()["rooms"]
    assert teacher_rooms[0]["studentCount"] == 1

    sf = get_session_factory(settings)
    with sf() as db:
        memberships = db.scalar(select(func.count(Membership.id)))
        assert memberships == 1


def test_gemini_grounded_feedback_respects_sympy_and_blocks_answer_leaks(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "grounded_hints.db"
    settings = Settings(
        app_env="development",
        database_url=f"sqlite:///{db_file.as_posix()}",
        gemini_api_key="AIzaTestGroundedHintsKey12345",
        gemini_model="gemini-3.5-flash-lite",
        gemini_grounded_hints=True,
        cors_origins=["http://localhost:5173"],
    )
    models = _MockModels(
        [
            # 1. Valid grounded EN hint without revealing x = 4
            SimpleNamespace(
                text=json.dumps(
                    {
                        "hint": "Look at +3 on the left side — what inverse operation moves it across '='?",
                        "explanation": "Adding 3 on the right side does not undo +3 on the left.",
                    }
                )
            ),
            # 2. Leak attempt containing root '4' -> must be rejected and fall back safely
            SimpleNamespace(
                text=json.dumps(
                    {
                        "hint": "Subtract 3 so x = 4.",
                        "explanation": "The answer is 4.",
                    }
                )
            ),
            # 3. Gemini runtime error -> graceful fallback
            RuntimeError("transient error"),
        ]
    )
    tutor_service = TutorService(
        settings=settings,
        client_factory=lambda _k: _MockClient(models),
    )
    app = create_app(settings=settings)
    app.dependency_overrides[get_tutor_service] = lambda: tutor_service
    client = TestClient(app)

    assert (
        client.post(
            "/api/auth/register",
            json={
                "name": "Student",
                "email": "grounded@school.edu",
                "password": "student-password-1",
                "role": "student",
            },
        ).status_code
        == 201
    )
    aid = client.post(
        "/api/attempts",
        json={"mode": "private", "problemText": "2x+3=11", "equations": ["2x+3=11"]},
    ).json()["id"]
    assert (
        client.post(
            f"/api/attempts/{aid}/confirm",
            json={
                "problemText": "2x+3=11",
                "equations": ["2x+3=11"],
                "lines": ["2x+3=11", "2x=14"],
            },
        ).status_code
        == 200
    )

    c1 = client.post(
        f"/api/attempts/{aid}/check",
        json={
            "request_id": "req-grounded-1",
            "lines": ["2x+3=11", "2x=14"],
            "language": "en",
        },
    )
    assert c1.status_code == 200
    assert "inverse operation" in c1.json()["hint"]
    assert c1.json()["status"] == "incorrect"
    assert c1.json()["firstWrongLine"] == 2
    assert c1.json()["answerLocked"] is True

    c2 = client.post(
        f"/api/attempts/{aid}/check",
        json={
            "request_id": "req-grounded-2",
            "lines": ["2x+3=11", "2x=15"],
            "language": "en",
        },
    )
    assert c2.status_code == 200
    assert "4" not in c2.json()["hint"]
    assert "4" not in (c2.json()["explanation"] or "")

    c3 = client.post(
        f"/api/attempts/{aid}/check",
        json={
            "request_id": "req-grounded-3",
            "lines": ["2x+3=11", "2x=16"],
            "language": "en",
        },
    )
    assert c3.status_code == 200
    assert c3.json()["status"] == "incorrect"
    assert c3.json()["hint"]
    assert models.calls == 3


def test_concurrent_distinct_checks_do_not_lose_attempt_count(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrent_checks.db"
    settings = Settings(
        app_env="development",
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
    )
    app = create_app(settings=settings)
    client = TestClient(app)
    assert (
        client.post(
            "/api/auth/register",
            json={
                "name": "Concurrent Student",
                "email": "concurrent@school.edu",
                "password": "student-password-1",
                "role": "student",
            },
        ).status_code
        == 201
    )
    user_id = str(client.get("/api/me").json()["id"])

    sf = get_session_factory(settings)
    repo = DatabaseAttemptRepository(sf)
    service = AttemptService(repo, repo)

    async def _run_concurrent() -> tuple[int, int, int, int]:
        created = await service.create_attempt(
            user_id,
            AttemptCreateRequest(
                mode="private",
                problemText="2x+3=11",
                equations=["2x+3=11"],
            ),
        )
        await service.confirm_attempt(
            created.id,
            user_id,
            AttemptConfirmRequest(
                problemText="2x+3=11",
                equations=["2x+3=11"],
                lines=["2x+3=11", "2x=14"],
            ),
        )
        r1, r2 = await asyncio.gather(
            service.check_attempt(
                created.id,
                user_id,
                AttemptCheckRequest(
                    request_id="concurrent-req-1",
                    lines=["2x+3=11", "2x=14"],
                    language="en",
                ),
            ),
            service.check_attempt(
                created.id,
                user_id,
                AttemptCheckRequest(
                    request_id="concurrent-req-2",
                    lines=["2x+3=11", "2x=15"],
                    language="en",
                ),
            ),
        )
        loaded = await service.get_attempt(created.id, user_id)
        return r1.attemptCount, r2.attemptCount, loaded.attemptCount, loaded.hintProgress

    c1, c2, final_count, final_hints = asyncio.run(_run_concurrent())
    assert {c1, c2} == {1, 2}
    assert final_count == 2
    assert final_hints == 2
    with sf() as db:
        step_checks = db.scalar(select(func.count(StepCheck.id)))
        assert step_checks == 2


def test_leak_guard_rejects_equivalent_expressions_unicode_and_indirect_disclosures() -> None:
    visible = "2x + 3 = 11\n2x = 14"
    assert _contains_leaked_answer(
        "Dividing gives 8/2 on the right side.",
        forbidden_answer="x = 4",
        visible_input_text=visible,
    )
    assert _contains_leaked_answer(
        "Notice you get 4.0 after subtracting.",
        forbidden_answer="x = 4",
        visible_input_text=visible,
    )
    assert _contains_leaked_answer(
        "So x equals four here.",
        forbidden_answer="x = 4",
        visible_input_text=visible,
    )
    assert _contains_leaked_answer(
        "अंतिम उत्तर निकालने पर मान मिलता है।",
        forbidden_answer="x = 4",
        visible_input_text=visible,
    )
    assert _contains_leaked_answer(
        "Look closely: x = −3 solves it.",
        forbidden_answer="x = -3",
        visible_input_text="x + 3 = 0\nx = 3",
    )
    assert _contains_leaked_answer(
        "Try evaluating 1.5.",
        forbidden_answer="x = 3/2",
        visible_input_text="2x = 3",
    )
    assert not _contains_leaked_answer(
        "Check the operation you used to remove +3 from the left side.",
        forbidden_answer="x = 4",
        visible_input_text=visible,
    )
    assert normalize_database_url("postgres://user:pass@host/db").startswith(
        "postgresql+psycopg://"
    )
