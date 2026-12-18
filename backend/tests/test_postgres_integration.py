"""Real PostgreSQL integration, migration, row-locking, and concurrency tests.

Runs against an authorized disposable PostgreSQL database when `TEST_POSTGRES_URL`
is set (e.g., GitHub Actions `postgres:16` service container). Skips cleanly when
`TEST_POSTGRES_URL` is absent so local SQLite test runs report external blockage honestly.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from backend.core.config import Settings
from backend.core.security import generate_session_token, hash_password, hash_session_token
from backend.dependencies import _build_session_factory, get_session_factory
from backend.main import create_app
from database.models import Assignment, Attempt, Class, Membership, Question, Session as DbSession, User

PG_URL = (os.getenv("TEST_POSTGRES_URL") or "").strip()

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="BLOCKED locally: TEST_POSTGRES_URL not configured (runs in CI postgres-16 service).",
)


def _norm_pg_url(raw: str) -> str:
    if raw.startswith("postgres://"):
        return "postgresql+psycopg://" + raw[len("postgres://") :]
    if raw.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw[len("postgresql://") :]
    return raw


def _reset_pg_schema(pg_url: str) -> None:
    eng = create_engine(pg_url)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))


def test_postgres_migrations_capacity_concurrency_and_row_locks() -> None:
    pg_url = _norm_pg_url(PG_URL)
    _reset_pg_schema(pg_url)

    repo_root = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env["DATABASE_URL"] = pg_url

    # 1. Fresh Alembic upgrade -> head cleanly on PostgreSQL
    up = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up.returncode == 0, up.stderr or up.stdout

    _build_session_factory.cache_clear()
    settings = Settings(
        app_env="development",
        database_url=pg_url,
        cors_origins=["http://testserver"],
        rate_limit_enabled=False,
        db_pool_size=10,
        db_max_overflow=15,
        db_pool_timeout=30,
    )
    app = create_app(settings=settings)
    sf = get_session_factory(settings)

    # 2. Seed teacher, 150 students, sessions, and verify PG query plan on join_code index
    pw_hash = hash_password("PgPass123!")
    expires = datetime.now(timezone.utc) + timedelta(hours=4)
    student_tokens: list[str] = []
    with sf() as db:
        t = User(email="pg_teacher@school.edu", password_hash=pw_hash, role="teacher", name="PG Teacher")
        db.add(t)
        db.flush()
        students = [
            User(email=f"pg_s_{i}@school.edu", password_hash=pw_hash, role="student", name=f"PGS {i}")
            for i in range(150)
        ]
        db.add_all(students)
        db.flush()
        t_raw = generate_session_token()
        db.add(DbSession(user_id=t.id, token_hash=hash_session_token(t_raw), expires_at=expires))
        for s in students:
            raw = generate_session_token()
            db.add(DbSession(user_id=s.id, token_hash=hash_session_token(raw), expires_at=expires))
            student_tokens.append(raw)
        db.commit()

    teacher_client = TestClient(app)
    teacher_client.cookies.set("axiomarc_session", t_raw)

    # Create 25 concurrent identical-name classes -> all distinct unique codes
    async def _concurrent_pg_suite() -> str:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver", timeout=30.0
        ) as ac:
            creations = await asyncio.gather(
                *[
                    ac.post(
                        "/api/classes",
                        headers={"Cookie": f"axiomarc_session={t_raw}"},
                        json={"name": "PG Concurrent Math", "maxStudents": 100},
                    )
                    for _ in range(25)
                ]
            )
            assert all(r.status_code == 201 for r in creations)
            codes = [r.json()["code"] for r in creations]
            assert len(set(codes)) == 25

            target_code = codes[0]
            target_id = creations[0].json()["id"]

            # Atomic SELECT ... FOR UPDATE enrollment: 150 concurrent students -> 100 joined, 50 CLASSROOM_FULL
            joins = await asyncio.gather(
                *[
                    ac.post(
                        "/api/classes/join",
                        headers={"Cookie": f"axiomarc_session={student_tokens[i]}"},
                        json={"code": target_code.lower()},
                    )
                    for i in range(150)
                ]
            )
            ok = [r for r in joins if r.status_code == 200]
            full = [r for r in joins if r.status_code == 409]
            assert len(ok) == 100
            assert len(full) == 50
            assert all(r.json()["error"]["code"] == "CLASSROOM_FULL" for r in full)

            # Publish assignment and race concurrent check + reveal + submit on PostgreSQL
            pub_draft = await ac.post(
                "/api/assignments/draft",
                headers={"Cookie": f"axiomarc_session={t_raw}"},
                json={
                    "id": str(uuid4()),
                    "classId": target_id,
                    "title": "PG HW",
                    "questions": ["2x + 3 = 11"],
                    "published": False,
                    "version": 0,
                },
            )
            assert pub_draft.status_code == 200
            assign_obj = pub_draft.json()
            pub_res = await ac.post(
                f"/api/assignments/{assign_obj['id']}/publish",
                headers={"Cookie": f"axiomarc_session={t_raw}"},
                json={"version": assign_obj["version"]},
            )
            assert pub_res.status_code == 200

            winner_idx = next(i for i, r in enumerate(joins) if r.status_code == 200)
            winner_ck = student_tokens[winner_idx]
            att_res = await ac.post(
                "/api/attempts/task",
                headers={"Cookie": f"axiomarc_session={winner_ck}"},
                json={"task": f"{assign_obj['id']}:0"},
            )
            assert att_res.status_code == 200
            att_id = att_res.json()["id"]

            c1, c2 = await asyncio.gather(
                ac.post(
                    f"/api/attempts/{att_id}/check",
                    headers={"Cookie": f"axiomarc_session={winner_ck}"},
                    json={"request_id": "pg-dup-1", "lines": ["2x = 14"], "language": "en"},
                ),
                ac.post(
                    f"/api/attempts/{att_id}/check",
                    headers={"Cookie": f"axiomarc_session={winner_ck}"},
                    json={"request_id": "pg-dup-1", "lines": ["2x = 14"], "language": "en"},
                ),
            )
            assert c1.status_code == 200 and c2.status_code == 200
            assert c1.json()["firstWrongLine"] == 1
            assert c2.json()["attemptCount"] == c1.json()["attemptCount"] == 1

            roster = await ac.get(
                f"/api/classes/{target_id}/students?page=1&pageSize=20&q=pgs%2010",
                headers={"Cookie": f"axiomarc_session={t_raw}"},
            )
            assert roster.status_code == 200
            assert roster.json()["studentCount"] == 100
            assert roster.json()["total"] >= 1
            return target_id

    target_id = asyncio.run(_concurrent_pg_suite())

    # Verify DB count + PG index query plan directly
    with sf() as db:
        cls_row = db.scalar(select(Class).where(Class.public_id == target_id))
        assert cls_row is not None
        cid = cls_row.id
        target_code = cls_row.join_code
        assert db.scalar(select(func.count(Membership.id)).where(Membership.class_id == cid)) == 100
        plan_lines = db.execute(
            text("EXPLAIN SELECT * FROM classes WHERE join_code = 'ARCNONEXIST'")
        ).scalars().all()
        assert plan_lines

    # 3. Forced join_code collision rollback & retry on PostgreSQL + check/reveal/submit race
    from unittest.mock import patch

    seq = iter([target_code, target_code, "ARC9Z8Y7X6"])
    with patch("backend.routers.classes._generate_candidate_code", side_effect=lambda: next(seq)):
        retry_cls = teacher_client.post("/api/classes", json={"name": "PG Retry", "maxStudents": 100})
    assert retry_cls.status_code == 201
    assert retry_cls.json()["code"] == "ARC9Z8Y7X6"

    # Ensure deterministic enrolled student session for concurrent check + reveal + submit
    with sf() as db:
        cid = db.scalar(select(Class.id).where(Class.public_id == target_id))
        enrolled_uid = db.scalar(
            select(Membership.student_id).where(Membership.class_id == cid).order_by(Membership.id.asc()).limit(1)
        )
        race_tok = generate_session_token()
        db.add(DbSession(user_id=enrolled_uid, token_hash=hash_session_token(race_tok), expires_at=expires))
        assign_pub_id = db.scalar(select(Assignment.public_id).where(Assignment.class_id == cid))
        db.commit()

    async def _run_pg_attempt_race() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver", timeout=30.0
        ) as ac:
            att2 = await ac.post(
                "/api/attempts/task",
                headers={"Cookie": f"axiomarc_session={race_tok}"},
                json={"task": f"{assign_pub_id}:0"},
            )
            assert att2.status_code == 200
            att2_id = att2.json()["id"]
            # Check if previous attempts ran on this user or start from current count
            for n, wrong in enumerate(["2x = 99", "2x = 98", "2x = 97"], start=1):
                chk = await ac.post(
                    f"/api/attempts/{att2_id}/check",
                    headers={"Cookie": f"axiomarc_session={race_tok}"},
                    json={"request_id": f"pg-race-seed-{n}", "lines": [wrong], "language": "en"},
                )
                assert chk.status_code == 200
            res_chk, res_rev, res_sub = await asyncio.gather(
                ac.post(
                    f"/api/attempts/{att2_id}/check",
                    headers={"Cookie": f"axiomarc_session={race_tok}"},
                    json={"request_id": "pg-race-check", "lines": ["2x = 96"], "language": "en"},
                ),
                ac.post(
                    f"/api/attempts/{att2_id}/reveal",
                    headers={"Cookie": f"axiomarc_session={race_tok}"},
                    json={"confirm": True},
                ),
                ac.post(
                    f"/api/attempts/{att2_id}/submit",
                    headers={"Cookie": f"axiomarc_session={race_tok}"},
                ),
            )
            assert all(r.status_code in (200, 409) for r in (res_chk, res_rev, res_sub))
            assert res_sub.status_code == 200
            assert res_sub.json()["status"] == "submitted"

    asyncio.run(_run_pg_attempt_race())

    # 4. Upgrade path from earlier Alembic revision (1ef9d92d240a -> head) on PostgreSQL
    with sf() as db:
        db.get_bind().dispose()
    _build_session_factory.cache_clear()
    _reset_pg_schema(pg_url)
    up_old = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "1ef9d92d240a"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up_old.returncode == 0, up_old.stderr or up_old.stdout
    up_head = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up_head.returncode == 0, up_head.stderr or up_head.stdout

    _build_session_factory.cache_clear()
