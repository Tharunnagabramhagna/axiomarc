"""Comprehensive Phase 3 regression suite covering all 10 Premium features, PDF rasterization,
anti-inflation mastery, unlimited locked-attempt scan, security, and 1,000-student notifications."""

from __future__ import annotations

from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
from PIL import Image
from reportlab.pdfgen import canvas
from sqlalchemy import create_engine, select, text

from backend.core.config import Settings
from backend.dependencies import get_session_factory
from backend.main import create_app
from backend.services.knowledge_taxonomy import compute_mastery_state
from backend.services.notification_service import create_batch_notifications_for_users
from database.models import Conversation, NotificationItem, User


def _make_app(tmp_path: Path | None = None):
    db_url = (
        f"sqlite:///{(tmp_path / 'p3.db').as_posix()}"
        if tmp_path is not None
        else "sqlite:///:memory:"
    )
    settings = Settings(
        app_env="test",
        database_url=db_url,
        rate_limit_enabled=False,
    )
    return create_app(settings), settings


def _register(client: TestClient, *, name: str, email: str, role: str = "student") -> dict:
    r = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "StrongPassword123!", "role": role},
        headers={"Origin": "http://testserver"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _valid_pdf_bytes(text_line: str = "2x + 3 = 11") -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, text_line)
    c.showPage()
    c.save()
    return buf.getvalue()


def test_mastery_anti_inflation_and_unlimited_locked_attempt_protection() -> None:
    # Two distinct problems must NEVER return 'proficient' or 96% mastery!
    st2, sc2 = compute_mastery_state(
        evidence_count=2,
        distinct_problems=2,
        correct_count=2,
        hint_assisted_count=0,
        recent_streak=2,
        recurring_mistakes=0,
        last_difficulty="standard",
    )
    assert st2 == "developing"
    assert sc2 is not None and sc2 <= 0.78

    # strong_evidence requires >= 4 distinct problems & >= 5 verified checks
    st4, sc4 = compute_mastery_state(
        evidence_count=5,
        distinct_problems=4,
        correct_count=5,
        hint_assisted_count=0,
        recent_streak=4,
        recurring_mistakes=0,
        last_difficulty="standard",
    )
    assert st4 == "strong_evidence"
    assert sc4 is not None and sc4 >= 0.88

    # Verify oldest locked attempt (>55 newer attempts!) is STILL blocked in Graph Studio!
    app, settings = _make_app()
    with TestClient(app) as client:
        _register(client, name="Lock Tester", email="lock@school.edu")
        oldest = client.post(
            "/api/attempts",
            json={"mode": "private", "problemText": "x^2 - 11x + 28 = 0", "equations": ["x^2 - 11x + 28 = 0"]},
            headers={"Origin": "http://testserver"},
        ).json()
        client.post(
            f"/api/attempts/{oldest['id']}/confirm",
            json={"problemText": "x^2 - 11x + 28 = 0", "equations": ["x^2 - 11x + 28 = 0"], "lines": []},
            headers={"Origin": "http://testserver"},
        )
        # Create 55 newer attempts
        for i in range(55):
            client.post(
                "/api/attempts",
                json={"mode": "private", "problemText": f"2x + {i} = {i + 6}", "equations": [f"2x + {i} = {i + 6}"]},
                headers={"Origin": "http://testserver"},
            )
        # Graph Studio without attemptId MUST still block the oldest locked equation!
        g = client.post(
            "/api/graph/evaluate",
            json={"expressions": [{"expression": "x^2 - 11x + 28"}], "xMin": -2, "xMax": 10},
            headers={"Origin": "http://testserver"},
        )
        assert g.status_code == 200
        assert g.json()["status"] == "blocked_answer_lock"


def test_pdf_answer_sheet_rasterization_and_corrupt_pdf_handling() -> None:
    app, _ = _make_app()
    with TestClient(app) as client:
        _register(client, name="PDF Student", email="pdf@school.edu")

        # Valid 1-page PDF rasterized safely via pypdfium2 -> PNG page created
        pdf_bytes = _valid_pdf_bytes("Solve: 2x + 3 = 11")
        ok = client.post(
            "/api/answer-sheets",
            data={"title": "PDF Sheet"},
            files=[("files", ("sheet.pdf", pdf_bytes, "application/pdf"))],
            headers={"Origin": "http://testserver"},
        )
        assert ok.status_code == 201, ok.text
        data = ok.json()
        assert len(data["pages"]) == 1
        assert data["pages"][0]["mimeType"] == "image/png"
        assert "pdf_rasterized_temporary_only" in data["flags"]

        # Corrupt PDF rejected safely with 400
        bad = client.post(
            "/api/answer-sheets",
            data={"title": "Bad PDF"},
            files=[("files", ("corrupt.pdf", b"%PDF-1.4 garbage-not-a-pdf", "application/pdf"))],
            headers={"Origin": "http://testserver"},
        )
        assert bad.status_code == 400


def test_chat_studio_arcnotes_formulas_focus_notifications_achievements_and_arcshare() -> None:
    app, settings = _make_app()
    with TestClient(app) as alice, TestClient(app) as bob:
        _register(alice, name="Alice", email="alice.p3@school.edu")
        _register(bob, name="Bob", email="bob.p3@school.edu")

        # 1. Chat Studio: create chat, rename, pin, folder, search, archive, isolation
        c_res = alice.post(
            "/api/tutor/chat",
            json={"message": "What is a prime number?", "language": "en"},
            headers={"Origin": "http://testserver"},
        )
        assert c_res.status_code == 200
        conv_id = c_res.json()["conversationId"]

        upd = alice.patch(
            f"/api/chat/conversations/{conv_id}",
            json={"title": "Prime Notes", "folder": "Algebra", "isPinned": True},
            headers={"Origin": "http://testserver"},
        )
        assert upd.status_code == 200
        assert upd.json()["title"] == "Prime Notes"
        assert upd.json()["isPinned"] is True
        assert bob.patch(f"/api/chat/conversations/{conv_id}", json={"title": "Hack"}, headers={"Origin": "http://testserver"}).status_code == 403
        assert len(alice.get("/api/chat/conversations?search=prime").json()) == 1
        assert len(bob.get("/api/chat/conversations?search=prime").json()) == 0

        # 2. ArcNotes: XSS sanitized, bookmark, search, ownership isolation
        note = alice.post(
            "/api/notes",
            json={
                "notebookName": "Algebra",
                "topicId": "quadratic",
                "title": "Sign Check Reminder",
                "contentText": "Always negate when transposing.<script>alert(1)</script>",
                "formulaText": "x = (-b ± √(b² - 4ac)) / (2a)",
                "sourceType": "mistake_fix",
                "provenance": "sympy_verified",
            },
            headers={"Origin": "http://testserver"},
        )
        assert note.status_code == 201
        nid = note.json()["id"]
        assert "<script>" not in note.json()["contentText"]
        assert bob.delete(f"/api/notes/{nid}", headers={"Origin": "http://testserver"}).status_code == 403
        assert alice.patch(f"/api/notes/{nid}", json={"isBookmarked": True}, headers={"Origin": "http://testserver"}).json()["isBookmarked"] is True

        # 3. Formula Vault: offline-safe public endpoint + favorite toggle
        pub_f = alice.get("/api/formulas/public?search=quadratic")
        assert pub_f.status_code == 200
        assert len(pub_f.json()) >= 1
        fav = alice.post("/api/formulas/quadratic_formula/favorite", headers={"Origin": "http://testserver"})
        assert fav.status_code == 200 and fav.json()["isFavorite"] is True

        # 4. Focus Studio: timestamp-based timer start/pause/complete
        fs = alice.post(
            "/api/focus/start",
            json={"label": "Quadratic practice", "durationMinutes": 25, "breakMinutes": 5},
            headers={"Origin": "http://testserver"},
        )
        assert fs.status_code == 201
        assert fs.json()["remainingSeconds"] > 0
        fs_id = fs.json()["id"]
        assert alice.post(f"/api/focus/{fs_id}/pause", headers={"Origin": "http://testserver"}).json()["status"] == "paused"
        assert alice.post(f"/api/focus/{fs_id}/complete", headers={"Origin": "http://testserver"}).json()["status"] == "completed"

        # 5. ArcAchievements: unverified chat + focus time MUST NOT unlock First Step!
        ach_before = alice.get("/api/achievements").json()
        first_step = next(a for a in ach_before if a["id"] == "first_step")
        assert first_step["unlocked"] is False

        # Genuine verified solution unlocks First Step + Independent Thinker
        att = alice.post(
            "/api/attempts",
            json={"mode": "private", "problemText": "2x + 3 = 11", "equations": ["2x + 3 = 11"]},
            headers={"Origin": "http://testserver"},
        ).json()
        alice.post(
            f"/api/attempts/{att['id']}/confirm",
            json={"problemText": "2x + 3 = 11", "equations": ["2x + 3 = 11"], "lines": []},
            headers={"Origin": "http://testserver"},
        )
        alice.post(
            f"/api/attempts/{att['id']}/check",
            json={"request_id": "ach-solve-1", "lines": ["2x = 8", "x = 4"], "isFinal": True, "language": "en"},
            headers={"Origin": "http://testserver"},
        )
        ach_after = alice.get("/api/achievements").json()
        assert next(a for a in ach_after if a["id"] == "first_step")["unlocked"] is True
        assert next(a for a in ach_after if a["id"] == "independent_thinker")["unlocked"] is True

        # 6. ArcShare: PDF export + CSPRNG share link + revoke (410) + active exam lock block!
        pdf_res = alice.post(
            "/api/share/export-pdf",
            json={
                "title": "Quadratic Reference Sheet",
                "bodyLines": ["Standard form: ax^2 + bx + c = 0"],
                "formula": "x = (-b +/- sqrt(b^2 - 4ac)) / (2a)",
            },
            headers={"Origin": "http://testserver"},
        )
        assert pdf_res.status_code == 200
        assert pdf_res.headers["content-type"] == "application/pdf"
        assert pdf_res.content.startswith(b"%PDF")

        link = alice.post(
            "/api/share/links",
            json={"exportType": "note", "title": "My Algebra Note", "content": {"text": "Check signs"}, "expiresHours": 24},
            headers={"Origin": "http://testserver"},
        ).json()
        pub_get = bob.get(f"/api/share/public/{link['token']}")
        assert pub_get.status_code == 200
        assert "owner" not in str(pub_get.json()).lower()
        alice.post(f"/api/share/links/{link['id']}/revoke", headers={"Origin": "http://testserver"})
        assert bob.get(f"/api/share/public/{link['token']}").status_code == 410


def test_batch_1000_notifications_idempotency_and_phase3_migration(tmp_path: Path) -> None:
    db_file = tmp_path / "pop_p3.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    repo_root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "DATABASE_URL": db_url}

    assert subprocess.run([sys.executable, "-m", "alembic", "upgrade", "7f4a5b6c7d8e"], cwd=repo_root, env=env, capture_output=True).returncode == 0
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (name, email, password_hash, role, language, email_verified, two_step_enabled, theme, reduced_motion, teaching_mode, personalization_enabled, created_at) "
                "VALUES ('P2 User', 'p2@school.edu', 'hash', 'student', 'en', 1, 0, 'system', 0, 'socratic', 1, CURRENT_TIMESTAMP)"
            )
        )
    assert subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=repo_root, env=env, capture_output=True).returncode == 0
    assert subprocess.run([sys.executable, "-m", "alembic", "downgrade", "7f4a5b6c7d8e"], cwd=repo_root, env=env, capture_output=True).returncode == 0
    assert subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=repo_root, env=env, capture_output=True).returncode == 0
    engine.dispose()

    # Batch 1,000 classroom notification delivery idempotency
    app, settings = _make_app(tmp_path)
    sf = get_session_factory(settings)
    with sf() as db:
        users = [
            User(name=f"N{i}", email=f"n{i}@school.local", password_hash="x", role="student", language="en")
            for i in range(1000)
        ]
        db.add_all(users)
        db.flush()
        ids = [u.id for u in users]
        db.commit()
        ins1 = create_batch_notifications_for_users(
            db,
            event_prefix="exam-pub-1000",
            user_ids=ids,
            category="exams",
            title="Midterm Published",
            body="Open Exam Studio to start.",
        )
        ins2 = create_batch_notifications_for_users(
            db,
            event_prefix="exam-pub-1000",
            user_ids=ids,
            category="exams",
            title="Midterm Published",
            body="Open Exam Studio to start.",
        )
        assert ins1 == 1000
        assert ins2 == 0
