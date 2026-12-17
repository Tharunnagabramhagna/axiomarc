"""Tests for request_id idempotency, grounded Gemini hints, and class join error semantics."""

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, inspect, select, text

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
from backend.services.math_verifier import verify_steps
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


def test_security_object_isolation_extract_auth_and_complexity_bounds(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "security_isolation.db"
    settings = Settings(
        app_env="development",
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
    )
    app = create_app(settings=settings)
    t1 = TestClient(app)
    t2 = TestClient(app)
    s1 = TestClient(app)
    anon = TestClient(app)

    # Unauthenticated /api/tutor/extract must be rejected in non-test environments
    unauth_ext = anon.post(
        "/api/tutor/extract",
        files={"file": ("tiny.png", b"\x89PNG\r\n\x1a\n", "image/png")},
    )
    assert unauth_ext.status_code == 401
    assert unauth_ext.json()["error"]["code"] == "UNAUTHORIZED"

    # Register two teachers and one student
    assert (
        t1.post(
            "/api/auth/register",
            json={
                "name": "Teacher One",
                "email": "t1-iso@school.edu",
                "password": "TeacherPass1!",
                "role": "teacher",
            },
        ).status_code
        == 201
    )
    assert (
        t2.post(
            "/api/auth/register",
            json={
                "name": "Teacher Two",
                "email": "t2-iso@school.edu",
                "password": "TeacherPass1!",
                "role": "teacher",
            },
        ).status_code
        == 201
    )
    assert (
        s1.post(
            "/api/auth/register",
            json={
                "name": "Student One",
                "email": "s1-iso@school.edu",
                "password": "StudentPass1!",
                "role": "student",
            },
        ).status_code
        == 201
    )

    # Oversized upload (>10 MB) returns 413 FILE_TOO_LARGE
    too_big = s1.post(
        "/api/tutor/extract",
        files={"file": ("huge.png", b"x" * (10 * 1024 * 1024 + 128), "image/png")},
    )
    assert too_big.status_code == 413
    assert too_big.json()["error"]["code"] == "FILE_TOO_LARGE"

    # Teacher 1 creates class & draft assignment; Teacher 2 cannot modify, publish, or inspect it
    room = t1.post("/api/classes", json={"name": "Physics"}).json()
    draft = t1.post(
        "/api/assignments/draft",
        json={
            "id": "iso-assign-1",
            "classId": room["id"],
            "title": "Week 1",
            "questions": ["2x+3=11"],
            "published": False,
            "version": 0,
        },
    )
    assert draft.status_code == 200

    assert (
        t2.post(
            "/api/assignments/draft",
            json={
                "id": "iso-assign-1",
                "classId": room["id"],
                "title": "Hijacked",
                "questions": ["x=1"],
                "published": False,
                "version": 1,
            },
        ).status_code
        == 403
    )
    assert (
        t2.post("/api/assignments/iso-assign-1/publish", json={"version": 1}).status_code
        == 403
    )
    assert t2.get(f"/api/classes/{room['id']}/insights").status_code == 403

    # Deeply nested power AST is rejected immediately without expensive SymPy expansion
    nested_res = verify_steps(["((((x+1)^6)^6)^6)^6 = 0"])
    assert nested_res.status == "unverified"
    assert nested_res.verification == "unverified"


def test_alembic_upgrade_head_on_fresh_database_has_step_check_constraint(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "alembic_fresh.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    repo_root = Path(__file__).resolve().parents[2]
    env = dict(os.environ)
    env["DATABASE_URL"] = db_url
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout

    engine = create_engine(db_url)
    try:
        insp = inspect(engine)
        uniques = insp.get_unique_constraints("step_checks")
        assert any(
            set(uc.get("column_names", [])) == {"attempt_id", "request_id"}
            for uc in uniques
        )
    finally:
        engine.dispose()


def test_alembic_upgrade_from_initial_revision_preserves_existing_data(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "alembic_upgrade_existing.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    repo_root = Path(__file__).resolve().parents[2]
    env = dict(os.environ)
    env["DATABASE_URL"] = db_url

    base_proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "1ef9d92d240a"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert base_proc.returncode == 0, base_proc.stderr or base_proc.stdout

    engine = create_engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (email, password_hash, role, created_at) "
                    "VALUES ('legacy@school.edu', 'hash', 'teacher', '2026-12-16 00:00:00')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO classes (teacher_id, name, join_code, created_at) "
                    "VALUES (1, 'Legacy Algebra', 'ARCLEG12', '2026-12-16 00:00:00')"
                )
            )
    finally:
        engine.dispose()

    head_proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert head_proc.returncode == 0, head_proc.stderr or head_proc.stdout

    engine2 = create_engine(db_url)
    try:
        with engine2.connect() as conn:
            row = conn.execute(
                text("SELECT name, join_code, public_id FROM classes WHERE join_code = 'ARCLEG12'")
            ).first()
            assert row is not None
            assert row[0] == "Legacy Algebra"
            user_cols = {c["name"] for c in inspect(engine2).get_columns("users")}
            assert {"name", "language"}.issubset(user_cols)
    finally:
        engine2.dispose()


def test_csrf_origin_corrupt_image_constant_pow_and_lock_gc(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "hardening_residual.db"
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
                "name": "Teacher CSRF",
                "email": "csrf@school.edu",
                "password": "TeacherPass1!",
                "role": "teacher",
            },
        ).status_code
        == 201
    )

    csrf_block = client.post(
        "/api/classes",
        headers={"Origin": "https://evil.example"},
        json={"name": "Blocked"},
    )
    assert csrf_block.status_code == 403
    assert csrf_block.json()["error"]["code"] == "CSRF_ORIGIN_MISMATCH"

    allowed = client.post(
        "/api/classes",
        headers={"Origin": "http://localhost:5173"},
        json={"name": "Allowed"},
    )
    assert allowed.status_code == 201

    corrupt = client.post(
        "/api/tutor/extract",
        files={"file": ("corrupt.png", b"not-a-valid-png-image", "image/png")},
    )
    assert corrupt.status_code == 422
    assert corrupt.json()["error"]["code"] == "INVALID_IMAGE"

    oversized_header = client.post(
        "/api/tutor/extract",
        headers={"Content-Length": str(12 * 1024 * 1024)},
        files={"file": ("small.png", b"x", "image/png")},
    )
    assert oversized_header.status_code == 413
    assert oversized_header.json()["error"]["code"] == "FILE_TOO_LARGE"

    assert verify_steps(["(999999999999999999999999^6)^6 = x"]).status == "unverified"
    assert verify_steps(["(((9^6)^6)^6)^6 = 0"]).status == "unverified"

    repo = DatabaseAttemptRepository(get_session_factory(settings))

    def _acquire_once() -> None:
        lock = repo._lock_for("ephemeral-attempt")
        assert lock is not None

    _acquire_once()
    import gc

    gc.collect()
    assert len(repo._attempt_locks) == 0


def test_residual_csrf_spoofed_headers_and_streaming_upload_limits(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "csrf_upload_stream.db"
    settings = Settings(
        app_env="production",
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["https://axiomarc.vercel.app"],
    )
    app = create_app(settings=settings)
    client = TestClient(app, base_url="https://axiomarc.vercel.app")

    # Login CSRF blocked before any cookie exists
    login_csrf = client.post(
        "/api/auth/login",
        headers={"Origin": "https://evil.example"},
        json={"email": "x@school.edu", "password": "Password123!"},
    )
    assert login_csrf.status_code == 403
    assert login_csrf.json()["error"]["code"] == "CSRF_ORIGIN_MISMATCH"

    # Spoofed Host / X-Forwarded-Host must NOT allow evil.example Origin
    assert (
        client.post(
            "/api/auth/register",
            headers={"Origin": "https://axiomarc.vercel.app"},
            json={
                "name": "Prod Teacher",
                "email": "prod@school.edu",
                "password": "TeacherPass1!",
                "role": "teacher",
            },
        ).status_code
        == 201
    )
    spoof_fwd = client.post(
        "/api/classes",
        headers={
            "Origin": "https://evil.example",
            "Host": "evil.example",
            "X-Forwarded-Host": "evil.example",
        },
        json={"name": "Spoofed"},
    )
    assert spoof_fwd.status_code == 403
    assert spoof_fwd.json()["error"]["code"] == "CSRF_ORIGIN_MISMATCH"

    # Origin: null and cross-site Referer without Origin must fail
    origin_null = client.post(
        "/api/classes",
        headers={"Origin": "null"},
        json={"name": "NullOrigin"},
    )
    assert origin_null.status_code == 403

    bad_referer = client.post(
        "/api/classes",
        headers={"Referer": "https://evil.example/form"},
        json={"name": "BadReferer"},
    )
    assert bad_referer.status_code == 403

    # Production cookie mutation with BOTH Origin and Referer missing must fail
    missing_both = client.post("/api/classes", json={"name": "NoOriginNoReferer"})
    assert missing_both.status_code == 403

    # Missing Origin with valid production Referer succeeds; explicit Sec-Fetch-Site: same-origin succeeds
    good_referer = client.post(
        "/api/classes",
        headers={"Referer": "https://axiomarc.vercel.app/classes"},
        json={"name": "VercelClass"},
    )
    assert good_referer.status_code == 201

    same_origin_hdr = client.post(
        "/api/classes",
        headers={
            "Origin": "https://axiomarc.vercel.app",
            "Sec-Fetch-Site": "same-origin",
        },
        json={"name": "VercelSameOrigin"},
    )
    assert same_origin_hdr.status_code == 201

    # HEIC is explicitly rejected (unvalidated decoder not present)
    heic = client.post(
        "/api/tutor/extract",
        headers={"Origin": "https://axiomarc.vercel.app"},
        files={"file": ("photo.heic", b"ftypheic", "image/heic")},
    )
    assert heic.status_code == 415
    assert heic.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

    # Multiple uploaded files or extra form fields are rejected
    multi_file = client.post(
        "/api/tutor/extract",
        headers={"Origin": "https://axiomarc.vercel.app"},
        files=[
            ("file", ("a.png", b"\x89PNG\r\n\x1a\n", "image/png")),
            ("extra", ("b.png", b"\x89PNG\r\n\x1a\n", "image/png")),
        ],
    )
    assert multi_file.status_code == 400
    assert multi_file.json()["error"]["code"] == "INVALID_UPLOAD"

    # Oversized pixel dimensions rejected cleanly before calling Gemini
    from io import BytesIO
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (10500, 10)).save(buf, format="PNG")
    wide_img = client.post(
        "/api/tutor/extract",
        headers={"Origin": "https://axiomarc.vercel.app"},
        files={"file": ("wide.png", buf.getvalue(), "image/png")},
    )
    assert wide_img.status_code == 413
    assert wide_img.json()["error"]["code"] == "FILE_TOO_LARGE"

    # Streaming chunked body > 11 MB WITHOUT Content-Length header rejected at ASGI layer
    session_val = client.cookies.get("axiomarc_session") or ""

    async def _chunked_stream_test() -> int:
        import httpx

        async def _chunks():
            yield b'------b\r\nContent-Disposition: form-data; name="file"; filename="huge.png"\r\nContent-Type: image/png\r\n\r\n'
            chunk = b"a" * (1024 * 1024)
            for _ in range(12):
                yield chunk

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="https://axiomarc.vercel.app",
            cookies={"axiomarc_session": session_val},
        ) as ac:
            resp = await ac.post(
                "/api/tutor/extract",
                headers={
                    "Origin": "https://axiomarc.vercel.app",
                    "Content-Type": "multipart/form-data; boundary=----b",
                },
                content=_chunks(),
            )
            return resp.status_code

    assert asyncio.run(_chunked_stream_test()) == 413


def test_repeated_is_final_incomplete_checks_cannot_bypass_answer_lock(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "isfinal_lock.db"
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
                "name": "Final Lock Student",
                "email": "finallock@school.edu",
                "password": "StudentPass1!",
                "role": "student",
            },
        ).status_code
        == 201
    )
    aid = client.post(
        "/api/attempts",
        json={
            "mode": "private",
            "problemText": "x^2 - 5x + 6 = 0",
            "equations": ["x^2 - 5x + 6 = 0"],
        },
    ).json()["id"]
    assert (
        client.post(
            f"/api/attempts/{aid}/confirm",
            json={
                "problemText": "x^2 - 5x + 6 = 0",
                "equations": ["x^2 - 5x + 6 = 0"],
                "lines": ["(x - 2)(x - 3) = 0", "x = 2"],
            },
        ).status_code
        == 200
    )

    # Transition from non-final valid working to first Check final answer counts 1 attempt
    step_check = client.post(
        f"/api/attempts/{aid}/check",
        json={
            "request_id": "fin-step-1",
            "lines": ["(x - 2)(x - 3) = 0", "x = 2"],
            "language": "en",
            "isFinal": False,
        },
    )
    assert step_check.status_code == 200
    assert step_check.json()["status"] == "correct"
    assert step_check.json()["attemptCount"] == 1

    f1 = client.post(
        f"/api/attempts/{aid}/check",
        json={
            "request_id": "fin-final-1",
            "lines": ["(x - 2)(x - 3) = 0", "x = 2"],
            "language": "en",
            "isFinal": True,
        },
    )
    assert f1.status_code == 200
    assert f1.json()["status"] == "incomplete"
    assert f1.json()["attemptCount"] == 2
    assert f1.json()["hintProgress"] == 1

    # Repeated Check final answer clicks with distinct request_ids must NOT increment further
    for idx in (2, 3, 4):
        f_rep = client.post(
            f"/api/attempts/{aid}/check",
            json={
                "request_id": f"fin-final-{idx}",
                "lines": ["(x - 2)(x - 3) = 0", "x = 2"],
                "language": "en",
                "isFinal": True,
            },
        )
        assert f_rep.status_code == 200
        assert f_rep.json()["attemptCount"] == 2
        assert f_rep.json()["hintProgress"] == 1
        assert f_rep.json()["answerLocked"] is True

    rev = client.post(f"/api/attempts/{aid}/reveal")
    assert rev.status_code == 200
    assert rev.json()["answerLocked"] is True
    assert rev.json()["finalAnswer"] is None


def test_whitespace_operator_formatting_and_marker_collision_cannot_unlock(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "ws_marker.db"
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
                "name": "WS Student",
                "email": "wsstudent@school.edu",
                "password": "StudentPass1!",
                "role": "student",
            },
        ).status_code
        == 201
    )
    aid = client.post(
        "/api/attempts",
        json={
            "mode": "private",
            "problemText": "2x + 3 = 11",
            "equations": ["2x + 3 = 11"],
        },
    ).json()["id"]
    assert (
        client.post(
            f"/api/attempts/{aid}/confirm",
            json={
                "problemText": "2x + 3 = 11",
                "equations": ["2x + 3 = 11"],
                "lines": ["2x = 14"],
            },
        ).status_code
        == 200
    )

    variants = [
        ["2x + 3 = 11", "2x = 14"],
        ["2x+3=11", "2x=14"],
        ["2x + 3 = 11", "2x= 14"],
        ["2x + 3 = 11", "∴ 2x = 14"],
    ]
    for idx, lines in enumerate(variants, start=1):
        resp = client.post(
            f"/api/attempts/{aid}/check",
            json={"request_id": f"ws-{idx}", "lines": lines, "language": "en"},
        )
        assert resp.status_code == 200
        assert resp.json()["attemptCount"] == 1
        assert resp.json()["hintProgress"] == 1
        assert resp.json()["answerLocked"] is True

    marker_probe = client.post(
        f"/api/attempts/{aid}/check",
        json={
            "request_id": "marker-probe-1",
            "lines": ["__STATE__:final_incomplete", "x = 2"],
            "language": "en",
        },
    )
    assert marker_probe.status_code == 200
    assert marker_probe.json()["status"] == "unverified"
    assert marker_probe.json()["attemptCount"] == 1
    assert "__STATE__" not in marker_probe.text


def test_concurrent_check_and_reveal_preserve_attempt_count_atomically(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "conc_reveal.db"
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
                "name": "Concurrent Reveal",
                "email": "concreveal@school.edu",
                "password": "StudentPass1!",
                "role": "student",
            },
        ).status_code
        == 201
    )
    aid = client.post(
        "/api/attempts",
        json={
            "mode": "private",
            "problemText": "2x + 3 = 11",
            "equations": ["2x + 3 = 11"],
        },
    ).json()["id"]
    assert (
        client.post(
            f"/api/attempts/{aid}/confirm",
            json={
                "problemText": "2x + 3 = 11",
                "equations": ["2x + 3 = 11"],
                "lines": ["2x = 14"],
            },
        ).status_code
        == 200
    )
    for idx, rhs in enumerate((14, 15, 16), start=1):
        r = client.post(
            f"/api/attempts/{aid}/check",
            json={"request_id": f"pre-{idx}", "lines": [f"2x = {rhs}"], "language": "en"},
        )
        assert r.status_code == 200
        assert r.json()["attemptCount"] == idx

    session_val = client.cookies.get("axiomarc_session") or ""

    async def _race() -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
        import httpx

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            cookies={"axiomarc_session": session_val},
        ) as ac:
            check_req = ac.post(
                f"/api/attempts/{aid}/check",
                json={
                    "request_id": "race-check-4",
                    "lines": ["2x + 3 = 11", "2x = 17"],
                    "language": "en",
                },
            )
            reveal_req = ac.post(f"/api/attempts/{aid}/reveal")
            check_resp, reveal_resp = await asyncio.gather(check_req, reveal_req)
            summary_resp = await ac.get(f"/api/attempts/{aid}")
            return check_resp.json(), reveal_resp.json(), summary_resp.json()

    check_body, reveal_body, summary_body = asyncio.run(_race())
    assert reveal_body["answerLocked"] is False
    assert reveal_body["finalAnswer"] == "x = 4"
    assert check_body["attemptCount"] == 4
    assert summary_body["attemptCount"] == 4
    assert summary_body["answerLocked"] is False
    assert summary_body["lines"] == ["2x + 3 = 11", "2x = 17"]


def test_full_lifecycle_concurrency_and_post_submit_immutability(
    tmp_path: Path,
) -> None:
    """Cover check+submit, reveal+submit, dup submit, dup/distinct checks, 3-way race, & independent DB sessions."""
    from sqlalchemy import func
    from backend.core.config import Settings
    from backend.dependencies import get_session_factory
    from backend.schemas.attempts import AttemptCheckRequest
    from backend.services.attempt_service import AttemptService
    from backend.services.database_repository import DatabaseAttemptRepository
    from database.models import StepCheck

    db_file = tmp_path / "lifecycle_conc.db"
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
                "name": "Lifecycle Student",
                "email": "lifeconc@school.edu",
                "password": "StudentPass1!",
                "role": "student",
            },
        ).status_code
        == 201
    )

    def _new_confirmed_attempt(pre_wrong: int = 0) -> str:
        aid = client.post(
            "/api/attempts",
            json={
                "mode": "private",
                "problemText": "2x + 3 = 11",
                "equations": ["2x + 3 = 11"],
            },
        ).json()["id"]
        assert (
            client.post(
                f"/api/attempts/{aid}/confirm",
                json={
                    "problemText": "2x + 3 = 11",
                    "equations": ["2x + 3 = 11"],
                    "lines": ["2x = 14"],
                },
            ).status_code
            == 200
        )
        for i in range(1, pre_wrong + 1):
            r = client.post(
                f"/api/attempts/{aid}/check",
                json={"request_id": f"seed-{aid}-{i}", "lines": [f"2x = {13 + i}"], "language": "en"},
            )
            assert r.status_code == 200
        return aid

    session_val = client.cookies.get("axiomarc_session") or ""

    # 1. Concurrent check + submit -> idempotent pre-submit replay works; new post-submit check rejected 409
    a_cs = _new_confirmed_attempt(pre_wrong=1)

    async def _run_cs_scenarios() -> None:
        import httpx

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            cookies={"axiomarc_session": session_val},
        ) as ac:
            r_chk, r_sub = await asyncio.gather(
                ac.post(
                    f"/api/attempts/{a_cs}/check",
                    json={"request_id": "cs-new", "lines": ["2x = 99"], "language": "en"},
                ),
                ac.post(f"/api/attempts/{a_cs}/submit"),
            )
            assert r_sub.status_code == 200
            assert r_chk.status_code in (200, 409)
            if r_chk.status_code == 409:
                assert r_chk.json()["error"]["code"] == "ATTEMPT_ALREADY_SUBMITTED"
                assert (await ac.get(f"/api/attempts/{a_cs}")).json()["attemptCount"] == 1
            else:
                assert r_chk.json()["attemptCount"] == 2
                assert (await ac.get(f"/api/attempts/{a_cs}")).json()["attemptCount"] == 2

            # Replay pre-submit check request_id still returns 200 cached response after submit
            replay = await ac.post(
                f"/api/attempts/{a_cs}/check",
                json={"request_id": f"seed-{a_cs}-1", "lines": ["2x = 14"], "language": "en"},
            )
            assert replay.status_code == 200
            assert replay.json()["attemptCount"] == 1

            # New post-submit check MUST be rejected 409 without mutating attemptCount
            post_chk = await ac.post(
                f"/api/attempts/{a_cs}/check",
                json={"request_id": "post-sub-chk", "lines": ["2x = 55"], "language": "en"},
            )
            assert post_chk.status_code == 409
            assert post_chk.json()["error"]["code"] == "ATTEMPT_ALREADY_SUBMITTED"

            # Post-submit reveal MUST be rejected 409
            post_rev = await ac.post(f"/api/attempts/{a_cs}/reveal")
            assert post_rev.status_code == 409
            assert post_rev.json()["error"]["code"] == "ATTEMPT_ALREADY_SUBMITTED"

            # 2. Concurrent reveal + submit
            a_rs = _new_confirmed_attempt(pre_wrong=3)
            r_rev, r_sub2 = await asyncio.gather(
                ac.post(f"/api/attempts/{a_rs}/reveal"),
                ac.post(f"/api/attempts/{a_rs}/submit"),
            )
            assert r_sub2.status_code == 200
            assert r_rev.status_code in (200, 409)
            summary_rs = (await ac.get(f"/api/attempts/{a_rs}")).json()
            assert summary_rs["status"] == "submitted"
            assert summary_rs["attemptCount"] == 3

            # 3. Concurrent duplicate submit -> exactly one 200, others 409
            a_ds = _new_confirmed_attempt(pre_wrong=1)
            dup_subs = await asyncio.gather(
                *[ac.post(f"/api/attempts/{a_ds}/submit") for _ in range(5)]
            )
            codes = sorted(r.status_code for r in dup_subs)
            assert codes == [200, 409, 409, 409, 409]
            assert (await ac.get(f"/api/attempts/{a_ds}")).json()["version"] == 3

            # 4. Concurrent duplicate check (same request_id AND whitespace variants)
            a_dc = _new_confirmed_attempt(pre_wrong=0)
            same_id_resps = await asyncio.gather(
                *[
                    ac.post(
                        f"/api/attempts/{a_dc}/check",
                        json={"request_id": "dup-same-1", "lines": ["2x = 14"], "language": "en"},
                    )
                    for _ in range(4)
                ]
            )
            assert all(r.status_code == 200 for r in same_id_resps)
            assert all(r.json()["attemptCount"] == 1 for r in same_id_resps)

            # 5. Concurrent distinct checks across two INDEPENDENT DatabaseAttemptRepository instances
            #    (bypasses shared in-process _attempt_locks so SQLite BEGIN IMMEDIATE isolation is exercised)
            a_indep = _new_confirmed_attempt(pre_wrong=0)
            sf = get_session_factory(settings)
            svc1 = AttemptService(DatabaseAttemptRepository(sf))
            svc2 = AttemptService(DatabaseAttemptRepository(sf))
            uid = (await ac.get("/api/me")).json()["id"]
            c1, c2, c3, c4 = await asyncio.gather(
                svc1.check_attempt(a_indep, uid, AttemptCheckRequest(request_id="ind-1", lines=["2x = 21"], language="en")),
                svc2.check_attempt(a_indep, uid, AttemptCheckRequest(request_id="ind-2", lines=["2x = 22"], language="en")),
                svc1.check_attempt(a_indep, uid, AttemptCheckRequest(request_id="ind-3", lines=["2x = 23"], language="en")),
                svc2.check_attempt(a_indep, uid, AttemptCheckRequest(request_id="ind-4", lines=["2x = 24"], language="en")),
            )
            assert sorted([c1.attemptCount, c2.attemptCount, c3.attemptCount, c4.attemptCount]) == [1, 2, 3, 4]
            assert (await ac.get(f"/api/attempts/{a_indep}")).json()["attemptCount"] == 4

            # 6. Concurrent 3-way check + reveal + submit race
            a_3way = _new_confirmed_attempt(pre_wrong=3)
            r3_chk, r3_rev, r3_sub = await asyncio.gather(
                ac.post(
                    f"/api/attempts/{a_3way}/check",
                    json={"request_id": "threeway-4", "lines": ["2x = 30"], "language": "en"},
                ),
                ac.post(f"/api/attempts/{a_3way}/reveal"),
                ac.post(f"/api/attempts/{a_3way}/submit"),
            )
            assert r3_sub.status_code == 200
            assert r3_chk.status_code in (200, 409)
            assert r3_rev.status_code in (200, 409)
            final_3way = (await ac.get(f"/api/attempts/{a_3way}")).json()
            assert final_3way["status"] == "submitted"
            expected_count = 4 if r3_chk.status_code == 200 else 3
            assert final_3way["attemptCount"] == expected_count
            with sf() as db:
                row_count = db.scalar(select(func.count()).select_from(StepCheck))
                assert row_count is not None and row_count > 0

    asyncio.run(_run_cs_scenarios())


def test_transaction_failure_and_rollback_leaves_clean_state_and_releases_lock(
    tmp_path: Path,
) -> None:
    """Simulated DB commit failure during check/reveal/submit must roll back cleanly and keep locks usable."""
    from backend.dependencies import get_session_factory
    from backend.schemas.attempts import AttemptCheckRequest
    from backend.services.attempt_service import AttemptService
    from backend.services.database_repository import DatabaseAttemptRepository
    from backend.services.in_memory_repository import InMemoryAttemptRepository

    db_file = tmp_path / "rollback.db"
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
            "name": "Rollback Student",
            "email": "rollback@school.edu",
            "password": "StudentPass1!",
            "role": "student",
        },
    )
    assert reg.status_code == 201
    uid = reg.json()["id"]

    aid = client.post(
        "/api/attempts",
        json={"mode": "private", "problemText": "2x + 3 = 11", "equations": ["2x + 3 = 11"]},
    ).json()["id"]
    client.post(
        f"/api/attempts/{aid}/confirm",
        json={"problemText": "2x + 3 = 11", "equations": ["2x + 3 = 11"], "lines": ["2x = 14"]},
    )
    for idx, rhs in enumerate((14, 15, 16), start=1):
        assert (
            client.post(
                f"/api/attempts/{aid}/check",
                json={"request_id": f"rb-pre-{idx}", "lines": [f"2x = {rhs}"], "language": "en"},
            ).status_code
            == 200
        )

    base_sf = get_session_factory(settings)

    class _FailingSession:
        def __init__(self, inner):
            self._inner = inner

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_val, exc_tb):
            return self._inner.__exit__(exc_type, exc_val, exc_tb)

        def commit(self):
            raise RuntimeError("Injected DB commit failure")

        def __getattr__(self, name):
            return getattr(self._inner, name)

    failing_repo = DatabaseAttemptRepository(lambda: _FailingSession(base_sf()))  # type: ignore[arg-type]
    failing_svc = AttemptService(failing_repo)

    async def _verify_rollbacks() -> None:
        for action in (
            failing_svc.check_attempt(
                aid, uid, AttemptCheckRequest(request_id="rb-fail-chk", lines=["2x = 77"], language="en")
            ),
            failing_svc.reveal_attempt(aid, uid),
            failing_svc.submit_attempt(aid, uid),
        ):
            try:
                await action
                raise AssertionError("Expected injected DB failure")
            except RuntimeError as exc:
                assert "Injected DB commit failure" in str(exc)

        # Verify authoritative DB state was NOT mutated by any failed transaction
        snap = client.get(f"/api/attempts/{aid}").json()
        assert snap["attemptCount"] == 3
        assert snap["answerLocked"] is True
        assert snap["status"] == "in_progress"
        assert snap["lines"] == ["2x = 16"]

        # Verify InMemoryAttemptRepository parity enforces submitted immutability identically
        mem_repo = InMemoryAttemptRepository()
        mem_svc = AttemptService(mem_repo)
        from backend.schemas.attempts import AttemptConfirmRequest, AttemptCreateRequest

        m_att = await mem_svc.create_attempt(
            "stu-mem", AttemptCreateRequest(mode="private", problemText="2x+3=11", equations=["2x+3=11"])
        )
        await mem_svc.confirm_attempt(
            m_att.id, "stu-mem", AttemptConfirmRequest(problemText="2x+3=11", equations=["2x+3=11"], lines=["2x=14"])
        )
        await mem_svc.submit_attempt(m_att.id, "stu-mem")
        from backend.core.errors import AppError

        for blocked in (
            mem_svc.check_attempt(m_att.id, "stu-mem", AttemptCheckRequest(request_id="m1", lines=["2x=9"], language="en")),
            mem_svc.reveal_attempt(m_att.id, "stu-mem"),
        ):
            try:
                await blocked
                raise AssertionError("Expected ATTEMPT_ALREADY_SUBMITTED")
            except AppError as err:
                assert err.code == "ATTEMPT_ALREADY_SUBMITTED"
                assert err.status_code == 409

    asyncio.run(_verify_rollbacks())

    # After failures rolled back and released locks, normal DB operations still succeed cleanly
    rev_ok = client.post(f"/api/attempts/{aid}/reveal")
    assert rev_ok.status_code == 200
    assert rev_ok.json()["answerLocked"] is False
    sub_ok = client.post(f"/api/attempts/{aid}/submit")
    assert sub_ok.status_code == 200
    assert sub_ok.json()["status"] == "submitted"
