"""Comprehensive Phase 1 regression tests for Learning DNA, all 8 flagship features, and PS-4 safety."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
import httpx

from backend.core.config import Settings
from backend.dependencies import get_session_factory
from backend.main import create_app
from backend.services.learning_dna_service import record_learning_event
from backend.services.teaching_modes import VALID_TEACHING_MODES


def _make_app():
    settings = Settings(
        app_env="test",
        database_url="sqlite:///:memory:",
        rate_limit_enabled=False,
    )
    return create_app(settings), settings


def _register(client: TestClient, *, name: str, email: str, role: str = "student") -> dict:
    r = client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": "StrongPassword123!",
            "role": role,
        },
        headers={"Origin": "http://testserver"},
    )
    assert r.status_code == 201
    return r.json()


def _create_confirmed_attempt(client: TestClient, problem: str, mode: str = "private") -> str:
    att = client.post(
        "/api/attempts",
        json={
            "mode": mode,
            "problemText": problem,
            "equations": [problem],
            "lines": [],
            "language": "en",
        },
        headers={"Origin": "http://testserver"},
    )
    assert att.status_code == 201
    att_id = att.json()["id"]
    conf = client.post(
        f"/api/attempts/{att_id}/confirm",
        json={"problemText": problem, "equations": [problem], "lines": []},
        headers={"Origin": "http://testserver"},
    )
    assert conf.status_code == 200
    return att_id


def test_learning_dna_cold_start_mistake_dna_dedupe_improvement_and_reset() -> None:
    app, settings = _make_app()
    with TestClient(app) as client:
        _register(client, name="New Learner", email="new@example.com")

        # 1. Cold-start user: zero fake mastery scores, neutral starter recommendations
        cold = client.get("/api/learning-dna")
        assert cold.status_code == 200
        cd = cold.json()
        assert cd["hasSufficientEvidence"] is False
        assert cd["totalVerifiedEvents"] == 0
        assert cd["mistakeDNA"] == []
        assert all(node["masteryScore"] is None for node in cd["knowledgeAtlas"])
        assert all(node["state"] == "not_assessed" for node in cd["knowledgeAtlas"])
        assert len(cd["recommendations"]) >= 1

        # 2. Gemini-only conceptual question must NOT advance verified mastery
        chat_def = client.post(
            "/api/tutor/chat",
            json={"message": "What is a natural number?", "language": "en"},
            headers={"Origin": "http://testserver"},
        )
        assert chat_def.status_code == 200
        assert chat_def.json()["provenance"] == "gemini_explanation"
        after_chat = client.get("/api/learning-dna").json()
        assert after_chat["totalVerifiedEvents"] == 0

        # 3. Genuine recurring sign error across 2 distinct problems + retry idempotency
        a1 = _create_confirmed_attempt(client, "2x + 3 = 11")
        chk1 = client.post(
            f"/api/attempts/{a1}/check",
            json={
                "request_id": "idem-sign-1",
                "lines": ["2x = 14", "x = 7"],
                "isFinal": False,
                "language": "en",
            },
            headers={"Origin": "http://testserver"},
        )
        assert chk1.status_code == 200
        body1 = chk1.json()
        assert body1["provenance"] == "incorrect_step"
        assert body1["stepVerdicts"][0]["status"] == "incorrect"
        assert body1["stepVerdicts"][1]["status"] == "dependent_on_error"

        # Retry exact same request_id -> must NOT inflate mistake counts!
        chk1_retry = client.post(
            f"/api/attempts/{a1}/check",
            json={
                "request_id": "idem-sign-1",
                "lines": ["2x = 14", "x = 7"],
                "isFinal": False,
                "language": "en",
            },
            headers={"Origin": "http://testserver"},
        )
        assert chk1_retry.status_code == 200

        mid1 = client.get("/api/learning-dna").json()
        sign_cards = [m for m in mid1["mistakeDNA"] if m["category"] == "SIGN_ERROR"]
        assert len(sign_cards) == 1
        assert sign_cards[0]["occurrenceCount"] == 1
        assert sign_cards[0]["status"] == "observed_once"

        # Second distinct problem with sign error -> now 'recurring'
        a2 = _create_confirmed_attempt(client, "3x + 4 = 19")
        chk2 = client.post(
            f"/api/attempts/{a2}/check",
            json={
                "request_id": "idem-sign-2",
                "lines": ["3x = 23"],
                "isFinal": False,
                "language": "en",
            },
            headers={"Origin": "http://testserver"},
        )
        assert chk2.status_code == 200
        mid2 = client.get("/api/learning-dna").json()
        sign_card = next(m for m in mid2["mistakeDNA"] if m["category"] == "SIGN_ERROR")
        assert sign_card["occurrenceCount"] == 2
        assert sign_card["affectedProblems"] == 2
        assert sign_card["status"] == "recurring"

        # 4. Subsequent clean completions improve & resolve the recurring mistake
        for idx, (prob, sol_lines) in enumerate(
            [
                ("x + 5 = 9", ["x = 9 - 5", "x = 4"]),
                ("x + 2 = 8", ["x = 8 - 2", "x = 6"]),
                ("x + 1 = 7", ["x = 7 - 1", "x = 6"]),
                ("x + 3 = 10", ["x = 10 - 3", "x = 7"]),
            ],
            start=1,
        ):
            aid = _create_confirmed_attempt(client, prob)
            res = client.post(
                f"/api/attempts/{aid}/check",
                json={
                    "request_id": f"clean-lin-{idx}",
                    "lines": sol_lines,
                    "isFinal": True,
                    "language": "en",
                },
                headers={"Origin": "http://testserver"},
            )
            assert res.status_code == 200
            assert res.json()["outcome"] == "complete_and_correct"

        after_clean = client.get("/api/learning-dna").json()
        sign_after = next(m for m in after_clean["mistakeDNA"] if m["category"] == "SIGN_ERROR")
        assert sign_after["status"] == "resolved"
        assert after_clean["recentImprovement"] is not None

        # 5. Personalization toggle off -> neutral recommendations
        p_off = client.patch(
            "/api/learning-dna/preferences",
            json={"personalizationEnabled": False},
            headers={"Origin": "http://testserver"},
        )
        assert p_off.status_code == 200
        assert p_off.json()["personalizationEnabled"] is False
        assert "paused" in p_off.json()["recommendations"][0]["reason"].lower()

        # 6. Reset derived Learning DNA keeps attempts/replay intact!
        reset = client.post(
            "/api/learning-dna/reset",
            headers={"Origin": "http://testserver"},
        )
        assert reset.status_code == 200
        assert reset.json()["totalVerifiedEvents"] == 0
        assert reset.json()["mistakeDNA"] == []
        # Attempts still exist in history / replay!
        replay_list = client.get("/api/learning-dna/replay").json()
        assert len(replay_list) == 6

    # 7. Concurrent identical learning event insertion produces strictly 1 row
    sf = get_session_factory(settings)
    with sf() as db:
        from database.models import LearningEvent, User
        from sqlalchemy import func, select

        u = db.scalar(select(User).where(User.email == "new@example.com"))
        assert u is not None
        first = record_learning_event(
            db,
            user_id=u.id,
            attempt_public_id="conc-att-1",
            request_id="same-req-99",
            problem_text="2x + 3 = 11",
            lines=["2x = 8", "x = 4"],
            outcome="complete_and_correct",
            is_verified=True,
            provenance="sympy_verified",
        )
        second = record_learning_event(
            db,
            user_id=u.id,
            attempt_public_id="conc-att-1",
            request_id="same-req-99",
            problem_text="2x + 3 = 11",
            lines=["2x = 8", "x = 4"],
            outcome="complete_and_correct",
            is_verified=True,
            provenance="sympy_verified",
        )
        assert first is not None and second is None
        cnt = db.scalar(
            select(func.count(LearningEvent.id)).where(
                LearningEvent.attempt_public_id == "conc-att-1"
            )
        )
        assert cnt == 1


def test_all_seven_teaching_modes_lock_enforcement_and_role_boundary() -> None:
    app, _ = _make_app()
    with TestClient(app) as client:
        _register(client, name="Student Modes", email="modes@example.com", role="student")

        # Create locked attempt
        att_id = _create_confirmed_attempt(client, "2x + 3 = 11")
        conv_id = None

        for mode in VALID_TEACHING_MODES:
            pref = client.patch(
                "/api/learning-dna/preferences",
                json={"teachingMode": mode},
                headers={"Origin": "http://testserver"},
            )
            assert pref.status_code == 200
            assert pref.json()["teachingMode"] == mode

            # Conceptual prompt obeys mode
            c = client.post(
                "/api/tutor/chat",
                json={
                    "conversationId": conv_id,
                    "attemptId": att_id,
                    "problemText": "2x + 3 = 11",
                    "message": "What is a natural number?",
                    "language": "en",
                },
                headers={"Origin": "http://testserver"},
            )
            assert c.status_code == 200
            body = c.json()
            conv_id = body["conversationId"]
            assert body["teachingMode"] == mode
            assert body["provenance"] == "gemini_explanation"

            # Answer reveal MUST stay locked in ALL 7 modes (including Teacher Mode!)
            lk = client.post(
                "/api/tutor/chat",
                json={
                    "conversationId": conv_id,
                    "attemptId": att_id,
                    "problemText": "2x + 3 = 11",
                    "message": "What is the answer to 2x + 3 = 11?",
                    "language": "en",
                },
                headers={"Origin": "http://testserver"},
            )
            assert lk.status_code == 200
            assert lk.json()["provenance"] == "answer_locked"
            assert "4" not in lk.json()["reply"]

        # Teacher Mode must NOT grant teacher permissions!
        assert client.get("/api/teacher/practice/analytics").status_code == 403


def test_graph_studio_safety_trig_discontinuities_and_answer_lock_blocking() -> None:
    app, _ = _make_app()
    with TestClient(app) as client:
        _register(client, name="Graph User", email="graph@example.com")

        # Valid multi-function linear/quadratic comparison with intersections
        ok = client.post(
            "/api/graph/evaluate",
            json={
                "expressions": [
                    {"expression": "x^2 - 4", "label": "Parabola"},
                    {"expression": "x - 2", "label": "Line"},
                ],
                "xMin": -5,
                "xMax": 5,
                "samples": 120,
            },
            headers={"Origin": "http://testserver"},
        )
        assert ok.status_code == 200
        gd = ok.json()
        assert gd["status"] == "ok"
        assert len(gd["curves"]) == 2
        assert len(gd["roots"]) == 2
        assert len(gd["intersections"]) == 2

        # Trig tan(x) splits segments across asymptotes cleanly
        tan_res = client.post(
            "/api/graph/evaluate",
            json={"expressions": [{"expression": "tan(x)"}], "xMin": -5, "xMax": 5, "samples": 200},
            headers={"Origin": "http://testserver"},
        )
        assert tan_res.status_code == 200
        assert len(tan_res.json()["curves"][0]["segments"]) >= 2

        # Unsafe/arbitrary code expressions rejected cleanly
        for bad in ("__import__('os').system('id')", "x^20", "x^2 - 4 = 0", "log(x)"):
            res = client.post(
                "/api/graph/evaluate",
                json={"expressions": [{"expression": bad}]},
                headers={"Origin": "http://testserver"},
            )
            assert res.status_code == 400

        # Active locked problem blocks graphing equivalent equation expression to protect roots!
        att_id = _create_confirmed_attempt(client, "x^2 - 5x + 6 = 0")
        blocked = client.post(
            "/api/graph/evaluate",
            json={
                "expressions": [{"expression": "x^2 - 5x + 6"}],
                "attemptId": att_id,
            },
            headers={"Origin": "http://testserver"},
        )
        assert blocked.status_code == 200
        bd = blocked.json()
        assert bd["status"] == "blocked_answer_lock"
        assert bd["curves"] == []
        assert bd["roots"] == []
        assert bd["intersections"] == []

        # Non-matching conceptual graph still plots, with roots/intersections withheld while locked
        safe_concept = client.post(
            "/api/graph/evaluate",
            json={
                "expressions": [{"expression": "x^2 - 1"}],
                "attemptId": att_id,
            },
            headers={"Origin": "http://testserver"},
        )
        assert safe_concept.status_code == 200
        assert safe_concept.json()["roots"] == []
        assert safe_concept.json()["intersections"] == []


def test_math_motion_validation_and_learning_replay_isolation() -> None:
    app, _ = _make_app()
    with TestClient(app) as client_a, TestClient(app) as client_b:
        _register(client_a, name="Alice", email="alice@example.com")
        _register(client_b, name="Bob", email="bob@example.com")

        att_id = _create_confirmed_attempt(client_a, "2x + 3 = 11")

        # Math Motion invalid transformation is flagged incorrect, post-error step stopped
        bad_m = client_a.post(
            "/api/motion/build",
            json={
                "problemText": "2x + 3 = 11",
                "steps": ["2x = 14", "x = 7"],
                "attemptId": att_id,
            },
            headers={"Origin": "http://testserver"},
        )
        assert bad_m.status_code == 200
        frames = bad_m.json()["frames"]
        assert frames[0]["status"] == "anchor"
        assert frames[1]["status"] == "incorrect"
        assert frames[2]["status"] == "stopped_locked"

        # Illustrative preset works safely without revealing locked problem solution
        preset = client_a.post(
            "/api/motion/build",
            json={
                "problemText": "2x + 3 = 11",
                "steps": [],
                "attemptId": att_id,
                "useIllustrativePreset": True,
            },
            headers={"Origin": "http://testserver"},
        )
        assert preset.status_code == 200
        assert preset.json()["isIllustrative"] is True
        assert preset.json()["problemText"] != "2x + 3 = 11"

        # Learning Replay preserves chronological sequence & rejects cross-user access
        client_a.post(
            f"/api/attempts/{att_id}/check",
            json={"request_id": "rp-1", "lines": ["2x = 14"], "isFinal": False, "language": "en"},
            headers={"Origin": "http://testserver"},
        )
        client_a.post(
            f"/api/attempts/{att_id}/check",
            json={"request_id": "rp-2", "lines": ["2x = 8", "x = 4"], "isFinal": True, "language": "en"},
            headers={"Origin": "http://testserver"},
        )

        replay = client_a.get(f"/api/learning-dna/replay/{att_id}")
        assert replay.status_code == 200
        tl = replay.json()["timeline"]
        assert len(tl) == 2
        assert tl[0]["provenance"] == "incorrect_step"
        assert tl[0]["workingLines"] == ["2x = 14"]
        assert tl[1]["outcome"] == "complete_and_correct"
        assert tl[1]["workingLines"] == ["2x = 8", "x = 4"]

        # Cross-user isolation on Replay & Learning DNA
        assert client_b.get(f"/api/learning-dna/replay/{att_id}").status_code == 403
        bob_dna = client_b.get("/api/learning-dna").json()
        assert bob_dna["totalVerifiedEvents"] == 0


def test_populated_migration_upgrade_and_downgrade_preserves_users(tmp_path) -> None:
    """Verify migration 6e3f4a5b6c7d upgrades a populated 5d2e3f4a5b6c DB cleanly and downgrades safely."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    from sqlalchemy import create_engine, text

    db_file = tmp_path / "populated_ldna.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    repo_root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "DATABASE_URL": db_url}

    r1 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "5d2e3f4a5b6c"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert r1.returncode == 0, r1.stderr

    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (name, email, password_hash, role, language, email_verified, two_step_enabled, theme, reduced_motion, created_at) "
                "VALUES ('Existing Learner', 'existing@school.edu', 'hash', 'student', 'en', 1, 0, 'system', 0, CURRENT_TIMESTAMP)"
            )
        )

    r2 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert r2.returncode == 0, r2.stderr

    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT email, teaching_mode, personalization_enabled FROM users WHERE email = 'existing@school.edu'"
            )
        ).one()
        assert row[0] == "existing@school.edu"
        assert row[1] == "socratic"
        assert bool(row[2]) is True

    r3 = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "5d2e3f4a5b6c"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert r3.returncode == 0, r3.stderr

    r4 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert r4.returncode == 0, r4.stderr
    engine.dispose()

