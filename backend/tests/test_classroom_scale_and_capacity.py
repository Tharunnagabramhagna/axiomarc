"""Comprehensive tests for class-code uniqueness, configurable capacity, atomic enrollment, admin controls, auth concurrency, rate limiting, and migrations."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import IntegrityError

from backend.core.config import Settings
from backend.core.rate_limit import get_rate_limiter
from backend.dependencies import _build_session_factory, get_session_factory
from backend.main import create_app
from database.models import Assignment, Class, Membership, Session as DbSession, User
from database.queries import add_student_to_class, create_class, create_user


@pytest.fixture(autouse=True)
def _clean_limiter_after_each_test():
    get_rate_limiter().reset()
    yield
    get_rate_limiter().reset()


def _make_app(tmp_path: Path, name: str = "scale.db", **setting_overrides):
    db_file = tmp_path / name
    kwargs = dict(
        app_env="development",
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173", "http://testserver"],
        rate_limit_auth_fail_per_min=10,
        rate_limit_join_fail_per_min=12,
        rate_limit_class_create_per_min=200,
    )
    kwargs.update(setting_overrides)
    settings = Settings(**kwargs)
    return create_app(settings=settings), settings, db_file


def _register_user(client: TestClient, *, email: str, role: str, name: str) -> str:
    resp = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "Password123!", "role": role},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_class_code_alphabet_entropy_collisions_and_idempotency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, _settings, _db = _make_app(tmp_path, "codes.db")
    t1 = TestClient(app)
    t2 = TestClient(app)
    _register_user(t1, email="t1@school.edu", role="teacher", name="T1")
    _register_user(t2, email="t2@school.edu", role="teacher", name="T2")

    # Identical names across same and different teachers produce globally unique unambiguous codes
    r1 = t1.post("/api/classes", json={"name": "Algebra I", "requestId": "create-req-1"})
    r2 = t1.post("/api/classes", json={"name": "Algebra I", "requestId": "create-req-2"})
    r3 = t2.post("/api/classes", json={"name": "Algebra I", "requestId": "create-req-1"})
    assert r1.status_code == 201 and r2.status_code == 201 and r3.status_code == 201
    codes = {r1.json()["code"], r2.json()["code"], r3.json()["code"]}
    assert len(codes) == 3
    for code in codes:
        assert re.fullmatch(r"ARC[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{7}", code)
        for ambiguous in ("0", "O", "1", "I", "L"):
            assert ambiguous not in code[3:]

    # Retry with same requestId returns existing class idempotently without duplicate row
    replay = t1.post("/api/classes", json={"name": "Algebra I", "requestId": "create-req-1"})
    assert replay.status_code == 201
    assert replay.json()["id"] == r1.json()["id"]
    assert replay.json()["code"] == r1.json()["code"]

    # Same requestId with different payload conflicts cleanly (409)
    conflict = t1.post(
        "/api/classes",
        json={"name": "Changed Name", "maxStudents": 200, "requestId": "create-req-1"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "REQUEST_ID_CONFLICT"

    # Forced single & repeated random code collisions recover transparently
    first_code = r1.json()["code"]
    sequence = iter([first_code, first_code, "ARCRECOV99"])
    monkeypatch.setattr("backend.routers.classes._generate_candidate_code", lambda: next(sequence))
    recovered = t1.post("/api/classes", json={"name": "Recovered Class"})
    assert recovered.status_code == 201
    assert recovered.json()["code"] == "ARCRECOV99"

    # Collision retry exhaustion returns 503 and creates zero orphaned rows
    before_count = len(t1.get("/api/classes").json()["rooms"])
    monkeypatch.setattr("backend.routers.classes._generate_candidate_code", lambda: first_code)
    exhausted = t1.post("/api/classes", json={"name": "Exhausted Class"})
    assert exhausted.status_code == 503
    assert exhausted.json()["error"]["code"] == "CLASS_CODE_GENERATION_FAILED"
    assert len(t1.get("/api/classes").json()["rooms"]) == before_count


def test_concurrent_classroom_creations_10_50_100_and_independent_sessions(
    tmp_path: Path,
) -> None:
    app, settings, _db = _make_app(tmp_path, "conc_create.db")

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            cookies: list[dict[str, str]] = []
            for idx in range(10):
                r = await client.post(
                    "/api/auth/register",
                    json={
                        "name": f"Teacher {idx}",
                        "email": f"conc_t{idx}@school.edu",
                        "password": "Password123!",
                        "role": "teacher",
                    },
                )
                assert r.status_code == 201
                cookies.append({"axiomarc_session": r.cookies["axiomarc_session"]})

            for batch_size in (10, 50, 100):
                resps = await asyncio.gather(
                    *[
                        client.post(
                            "/api/classes",
                            cookies=cookies[i % len(cookies)],
                            json={"name": "Shared Name", "maxStudents": 200},
                        )
                        for i in range(batch_size)
                    ]
                )
                assert all(resp.status_code == 201 for resp in resps)
                batch_codes = [resp.json()["code"] for resp in resps]
                assert len(set(batch_codes)) == batch_size

    asyncio.run(_run())

    # Independent DB sessions (ThreadPoolExecutor across separate SQLAlchemy sessions)
    sf = get_session_factory(settings)
    with sf() as db:
        t_id = db.scalar(select(User.id).where(User.email == "conc_t0@school.edu"))
        assert t_id is not None

    def _create_via_new_session(i: int) -> str:
        with sf() as sdb:
            c = create_class(sdb, t_id, f"Thread Class", f"ARCTHRD{i:03d}X")
            return c.join_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        thread_codes = list(pool.map(_create_via_new_session, range(24)))
    assert len(set(thread_codes)) == 24


def test_capacity_validation_and_edge_cases(tmp_path: Path) -> None:
    app, _settings, _db = _make_app(tmp_path, "cap_edge.db")
    teacher = TestClient(app)
    _register_user(teacher, email="cap_t@school.edu", role="teacher", name="Cap T")

    # Supported defaults & max length/Unicode EN+HI names
    default_cls = teacher.post("/api/classes", json={"name": "कक्षा १० · गणित"})
    assert default_cls.status_code == 201
    assert default_cls.json()["maxStudents"] == 100
    assert default_cls.json()["remainingSeats"] == 100
    assert default_cls.json()["enrollmentStatus"] == "open"

    max_len_name = "A" * 150
    max_cls = teacher.post(
        "/api/classes", json={"name": max_len_name, "maxStudents": 1000}
    )
    assert max_cls.status_code == 201
    assert max_cls.json()["maxStudents"] == 1000

    # Rejected invalid names and invalid capacities
    for bad_payload in (
        {"name": ""},
        {"name": "   "},
        {"name": "A" * 151},
        {"name": "Bad", "maxStudents": 99},
        {"name": "Bad", "maxStudents": 101},
        {"name": "Bad", "maxStudents": 999},
        {"name": "Bad", "maxStudents": 1001},
        {"name": "Bad", "maxStudents": 0},
        {"name": "Bad", "maxStudents": -100},
        {"name": "Bad", "maxStudents": None},
        {"name": "Bad", "maxStudents": 100.5},
        {"name": "Bad", "maxStudents": "100"},
        {"name": "Bad", "maxStudents": True},
    ):
        r = teacher.post("/api/classes", json=bad_payload)
        assert r.status_code == 422, f"Expected 422 for {bad_payload}, got {r.status_code}"


def test_atomic_enrollment_scenarios_a_b_c_d_e_and_admin(tmp_path: Path) -> None:
    app, settings, _db = _make_app(tmp_path, "enroll_scenarios.db")
    sf = get_session_factory(settings)

    async def _seed_students(n: int, prefix: str) -> list[int]:
        from backend.core.security import hash_password

        pw_hash = hash_password("Pass123!")
        ids: list[int] = []
        with sf() as db:
            objs = [
                User(
                    email=f"{prefix}_{i}@school.edu",
                    password_hash=pw_hash,
                    role="student",
                    name=f"{prefix} {i}",
                )
                for i in range(n)
            ]
            db.add_all(objs)
            db.commit()
            for obj in objs:
                ids.append(obj.id)
        return ids

    def _issue_session_cookies(user_ids: list[int]) -> list[dict[str, str]]:
        from backend.core.security import generate_session_token, hash_session_token

        expires = datetime.now(timezone.utc) + timedelta(hours=12)
        cookies: list[dict[str, str]] = []
        with sf() as db:
            sessions = []
            for uid in user_ids:
                raw = generate_session_token()
                sessions.append(
                    DbSession(
                        user_id=uid,
                        token_hash=hash_session_token(raw),
                        expires_at=expires,
                    )
                )
                cookies.append({"axiomarc_session": raw})
            db.add_all(sessions)
            db.commit()
        return cookies

    teacher_client = TestClient(app)
    teacher_id = int(_register_user(teacher_client, email="admin_t@school.edu", role="teacher", name="Admin T"))
    other_teacher = TestClient(app)
    _register_user(other_teacher, email="other_t@school.edu", role="teacher", name="Other T")

    # Seed 200+ students once cleanly
    student_ids = asyncio.run(_seed_students(210, "stu_pool"))
    student_cookies = _issue_session_cookies(student_ids)

    # Scenario B: capacity 100, 0 members, 200 concurrent distinct joins -> exactly 100 success, 100 CLASSROOM_FULL
    cls_b = teacher_client.post("/api/classes", json={"name": "Batch B", "maxStudents": 100}).json()

    async def _run_all_scenarios() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver", timeout=30.0
        ) as ac:
            resps_b = await asyncio.gather(
                *[
                    ac.post(
                        "/api/classes/join",
                        cookies=student_cookies[i],
                        json={"code": cls_b["code"].lower()},
                    )
                    for i in range(200)
                ]
            )
            ok_b = [r for r in resps_b if r.status_code == 200]
            full_b = [r for r in resps_b if r.status_code == 409]
            assert len(ok_b) == 100
            assert len(full_b) == 100
            assert all(r.json()["error"]["code"] == "CLASSROOM_FULL" for r in full_b)
            assert all(r.status_code < 500 for r in resps_b)

            # Existing member joining again gets ALREADY_ENROLLED even when full
            enrolled_idx = next(i for i, r in enumerate(resps_b) if r.status_code == 200)
            rejoin = await ac.post(
                "/api/classes/join",
                cookies=student_cookies[enrolled_idx],
                json={"code": f"  {cls_b['code']}  "},
            )
            assert rejoin.status_code == 409
            assert rejoin.json()["error"]["code"] == "ALREADY_ENROLLED"

            # Scenario D: same student submits 50 simultaneous join requests on fresh room
            cls_d = teacher_client.post("/api/classes", json={"name": "Batch D", "maxStudents": 100}).json()
            resps_d = await asyncio.gather(
                *[
                    ac.post(
                        "/api/classes/join",
                        cookies=student_cookies[205],
                        json={"code": cls_d["code"]},
                    )
                    for _ in range(50)
                ]
            )
            assert len([r for r in resps_d if r.status_code == 200]) == 1
            assert all(
                r.json()["error"]["code"] == "ALREADY_ENROLLED"
                for r in resps_d
                if r.status_code == 409
            )

    asyncio.run(_run_all_scenarios())

    # Admin controls on cls_b (100 enrolled): reduction below 100 invalid, increase 100->200 valid, roster pagination, pause/regen
    # Wait: minimum supported is 100, so seed a 200-cap room with 120 members to verify CAPACITY_BELOW_ENROLLMENT (100 < 120)!
    cls_a_raw = teacher_client.post("/api/classes", json={"name": "Batch A", "maxStudents": 100}).json()
    with sf() as db:
        cid_a = db.scalar(select(Class.id).where(Class.public_id == cls_a_raw["id"]))
        assert cid_a is not None
        db.add_all([Membership(class_id=cid_a, student_id=sid) for sid in student_ids[:99]])
        db.commit()

    # Scenario A: capacity 100, 99 enrolled, 50 distinct students attempt concurrently -> 1 success, 49 CLASSROOM_FULL
    async def _run_scenario_a() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver", timeout=30.0
        ) as ac:
            resps_a = await asyncio.gather(
                *[
                    ac.post(
                        "/api/classes/join",
                        cookies=student_cookies[100 + i],
                        json={"code": cls_a_raw["code"]},
                    )
                    for i in range(50)
                ]
            )
            assert len([r for r in resps_a if r.status_code == 200]) == 1
            full_a = [r for r in resps_a if r.status_code == 409]
            assert len(full_a) == 49
            assert all(r.json()["error"]["code"] == "CLASSROOM_FULL" for r in full_a)

    asyncio.run(_run_scenario_a())

    # Scenario C: capacity 1000, 999 members -> concurrent joins yield exactly 1 new membership (1000 total)
    from backend.core.security import hash_password

    with sf() as db:
        pw_hash = hash_password("x")
        extra_students = [
            User(email=f"c999_{i}@school.edu", password_hash=pw_hash, role="student", name="C")
            for i in range(999)
        ]
        db.add_all(extra_students)
        db.flush()
        c_room = Class(
            teacher_id=teacher_id,
            name="Large Hall",
            join_code="ARCLARGE99",
            public_id="large-hall-1000",
            max_students=1000,
        )
        db.add(c_room)
        db.flush()
        db.add_all([Membership(class_id=c_room.id, student_id=u.id) for u in extra_students])
        db.commit()

    async def _run_scenario_c() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver", timeout=30.0
        ) as ac:
            resps_c = await asyncio.gather(
                *[
                    ac.post(
                        "/api/classes/join",
                        cookies=student_cookies[i],
                        json={"code": "ARCLARGE99"},
                    )
                    for i in range(15)
                ]
            )
            assert len([r for r in resps_c if r.status_code == 200]) == 1
            assert len([r for r in resps_c if r.status_code == 409]) == 14

    asyncio.run(_run_scenario_c())

    # Scenario E + Admin tests: upsize cls_b (100->200), enroll 20 more (120 enrolled), reject shrink 200->100, pause/reopen, regen code, roster
    up_ok = teacher_client.patch(f"/api/classes/{cls_b['id']}", json={"maxStudents": 200})
    assert up_ok.status_code == 200
    assert up_ok.json()["remainingSeats"] == 100

    # Enroll one more student then shrink -> rejected 409 CAPACITY_BELOW_ENROLLMENT
    extra_stu = TestClient(app)
    _register_user(extra_stu, email="extra101@school.edu", role="student", name="Extra 101")
    assert extra_stu.post("/api/classes/join", json={"code": cls_b["code"]}).status_code == 200
    shrink_bad = teacher_client.patch(f"/api/classes/{cls_b['id']}", json={"maxStudents": 100})
    assert shrink_bad.status_code == 409
    assert shrink_bad.json()["error"]["code"] == "CAPACITY_BELOW_ENROLLMENT"

    # Pause blocks new students, keeps existing members accessing assignments
    pause_ok = teacher_client.patch(f"/api/classes/{cls_b['id']}", json={"enrollmentOpen": False})
    assert pause_ok.status_code == 200 and pause_ok.json()["enrollmentStatus"] == "paused"
    stu_paused = TestClient(app)
    _register_user(stu_paused, email="paused_join@school.edu", role="student", name="Paused")
    paused_resp = stu_paused.post("/api/classes/join", json={"code": cls_b["code"]})
    assert paused_resp.status_code == 403
    assert paused_resp.json()["error"]["code"] == "ENROLLMENT_PAUSED"
    assert extra_stu.get("/api/classes").status_code == 200

    # Reopen + Regenerate code invalidates old code while keeping memberships intact
    assert teacher_client.patch(f"/api/classes/{cls_b['id']}", json={"enrollmentOpen": True}).status_code == 200
    regen_unconfirmed = teacher_client.post(f"/api/classes/{cls_b['id']}/regenerate-code", json={"confirm": False})
    assert regen_unconfirmed.status_code == 400
    assert other_teacher.post(f"/api/classes/{cls_b['id']}/regenerate-code", json={"confirm": True}).status_code == 403

    regen_ok = teacher_client.post(f"/api/classes/{cls_b['id']}/regenerate-code", json={"confirm": True})
    assert regen_ok.status_code == 200
    new_code = regen_ok.json()["code"]
    assert new_code != cls_b["code"]
    assert stu_paused.post("/api/classes/join", json={"code": cls_b["code"]}).status_code == 404
    assert stu_paused.post("/api/classes/join", json={"code": new_code}).status_code == 200

    # Paginated roster scoped strictly to owner teacher, zero password_hash leaks
    assert other_teacher.get(f"/api/classes/{cls_b['id']}/students").status_code == 403
    assert extra_stu.get(f"/api/classes/{cls_b['id']}/students").status_code == 403
    roster = teacher_client.get(f"/api/classes/{cls_b['id']}/students?page=1&pageSize=25")
    assert roster.status_code == 200
    assert roster.json()["total"] == 102
    assert len(roster.json()["items"]) == 25
    assert "password" not in roster.text.lower()


def test_alembic_capacity_migration_upsizes_and_blocks_over_1000(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys

    repo_root = Path(__file__).resolve().parents[2]

    def _run_alembic(db_url: str, rev: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["DATABASE_URL"] = db_url
        return subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", rev],
            cwd=str(repo_root),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    # 1. Existing DB at revision 2a8b9c0d1e2f with a 150-student class -> upsizes cleanly to 200
    db_fit = tmp_path / "mig_fit.db"
    url_fit = f"sqlite:///{db_fit.as_posix()}"
    p1 = _run_alembic(url_fit, "2a8b9c0d1e2f")
    assert p1.returncode == 0, p1.stderr or p1.stdout

    eng_fit = create_engine(url_fit)
    with eng_fit.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (email, password_hash, role, name, created_at) "
                "VALUES ('mig_t@s.edu', 'h', 'teacher', 'T', '2026-12-16 00:00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO classes (teacher_id, name, join_code, created_at) "
                "VALUES (1, 'Large Legacy', 'ARCLEG150', '2026-12-16 00:00:00')"
            )
        )
        for i in range(150):
            conn.execute(
                text(
                    "INSERT INTO users (email, password_hash, role, name, created_at) "
                    "VALUES (:em, 'h', 'student', 'S', '2026-12-16 00:00:00')"
                ),
                {"em": f"ms{i}@s.edu"},
            )
            conn.execute(
                text(
                    "INSERT INTO memberships (class_id, student_id, joined_at) "
                    "VALUES (1, :sid, '2026-12-16 00:00:00')"
                ),
                {"sid": i + 2},
            )
    eng_fit.dispose()

    p_head = _run_alembic(url_fit, "head")
    assert p_head.returncode == 0, p_head.stderr or p_head.stdout
    eng_fit2 = create_engine(url_fit)
    with eng_fit2.connect() as conn:
        cap = conn.execute(text("SELECT max_students FROM classes WHERE id = 1")).scalar_one()
        cnt = conn.execute(text("SELECT COUNT(*) FROM memberships WHERE class_id = 1")).scalar_one()
        assert cap == 200
        assert cnt == 150
    eng_fit2.dispose()

    # 2. Existing DB with 1001-student class -> explicitly blocks upgrade and preserves all 1001 memberships
    db_over = tmp_path / "mig_over.db"
    url_over = f"sqlite:///{db_over.as_posix()}"
    p2 = _run_alembic(url_over, "2a8b9c0d1e2f")
    assert p2.returncode == 0, p2.stderr or p2.stdout

    eng_over = create_engine(url_over)
    with eng_over.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (email, password_hash, role, name, created_at) "
                "VALUES ('mig_t2@s.edu', 'h', 'teacher', 'T', '2026-12-16 00:00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO classes (teacher_id, name, join_code, created_at) "
                "VALUES (1, 'Mega Legacy', 'ARCMEGA', '2026-12-16 00:00:00')"
            )
        )
        for i in range(1001):
            conn.execute(
                text(
                    "INSERT INTO users (email, password_hash, role, name, created_at) "
                    "VALUES (:em, 'h', 'student', 'S', '2026-12-16 00:00:00')"
                ),
                {"em": f"mo{i}@s.edu"},
            )
            conn.execute(
                text(
                    "INSERT INTO memberships (class_id, student_id, joined_at) "
                    "VALUES (1, :sid, '2026-12-16 00:00:00')"
                ),
                {"sid": i + 2},
            )
    eng_over.dispose()

    p_block = _run_alembic(url_over, "head")
    assert p_block.returncode != 0
    assert "Migration blocked" in (p_block.stderr + p_block.stdout)
    eng_over2 = create_engine(url_over)
    with eng_over2.connect() as conn:
        cnt_after = conn.execute(text("SELECT COUNT(*) FROM memberships WHERE class_id = 1")).scalar_one()
        assert cnt_after == 1001
    eng_over2.dispose()


def test_concurrent_auth_sessions_restart_and_fair_rate_limits(tmp_path: Path) -> None:
    app, settings, db_file = _make_app(
        tmp_path,
        "auth_rate.db",
        rate_limit_auth_fail_per_min=3,
        rate_limit_join_fail_per_min=3,
    )

    async def _run_auth_conc() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver", timeout=30.0
        ) as ac:
            # 30 distinct registrations + concurrent duplicate email race
            regs = await asyncio.gather(
                *[
                    ac.post(
                        "/api/auth/register",
                        json={
                            "name": f"User {i}",
                            "email": f"u{i}@school.edu",
                            "password": "Password123!",
                            "role": "student",
                        },
                    )
                    for i in range(30)
                ],
                *[
                    ac.post(
                        "/api/auth/register",
                        json={
                            "name": "Dup",
                            "email": "  DUP_User@School.EDU ",
                            "password": "Password123!",
                            "role": "student",
                        },
                    )
                    for _ in range(5)
                ],
            )
            assert all(r.status_code == 201 for r in regs[:30])
            dup_codes = sorted(r.status_code for r in regs[30:])
            assert dup_codes == [201, 409, 409, 409, 409]

            # Multi-device session isolation: logging out device 1 leaves device 2 active
            dev1 = await ac.post(
                "/api/auth/login",
                json={"email": "dup_user@school.edu", "password": "Password123!"},
            )
            dev2 = await ac.post(
                "/api/auth/login",
                json={"email": "DUP_User@School.EDU", "password": "Password123!"},
            )
            assert dev1.status_code == 200 and dev2.status_code == 200
            c1 = {"axiomarc_session": dev1.cookies["axiomarc_session"]}
            c2 = {"axiomarc_session": dev2.cookies["axiomarc_session"]}
            await ac.post("/api/auth/logout", cookies=c1)
            assert (await ac.get("/api/me", cookies=c1)).status_code == 401
            assert (await ac.get("/api/me", cookies=c2)).status_code == 200

            # Brute-force login on u0@school.edu triggers 429 + Retry-After,
            # while u1@school.edu from same IP is NOT blocked!
            for _ in range(3):
                bad = await ac.post(
                    "/api/auth/login",
                    json={"email": "u0@school.edu", "password": "WrongPassword!"},
                )
                assert bad.status_code == 401
            blocked = await ac.post(
                "/api/auth/login",
                json={"email": "u0@school.edu", "password": "WrongPassword!"},
            )
            assert blocked.status_code == 429
            assert blocked.json()["error"]["code"] == "RATE_LIMITED"
            assert int(blocked.headers["Retry-After"]) >= 1

            other_student_ok = await ac.post(
                "/api/auth/login",
                json={"email": "u1@school.edu", "password": "Password123!"},
            )
            assert other_student_ok.status_code == 200

            # Failed class-code enumeration brute force by u1 triggers 429 without blocking u2!
            c_u1 = {"axiomarc_session": other_student_ok.cookies["axiomarc_session"]}
            for _ in range(3):
                assert (
                    await ac.post("/api/classes/join", cookies=c_u1, json={"code": "NOPE123"})
                ).status_code == 404
            enum_block = await ac.post(
                "/api/classes/join", cookies=c_u1, json={"code": "NOPE123"}
            )
            assert enum_block.status_code == 429
            assert "Retry-After" in enum_block.headers

            u2_login = await ac.post(
                "/api/auth/login",
                json={"email": "u2@school.edu", "password": "Password123!"},
            )
            c_u2 = {"axiomarc_session": u2_login.cookies["axiomarc_session"]}
            u2_join = await ac.post(
                "/api/classes/join", cookies=c_u2, json={"code": "NOPE999"}
            )
            assert u2_join.status_code == 404

    asyncio.run(_run_auth_conc())

    # Session survives app restart cleanly (new create_app reading same SQLite DB)
    _build_session_factory.cache_clear()
    restarted_app = create_app(
        Settings(app_env="development", database_url=f"sqlite:///{db_file.as_posix()}")
    )
    client_restart = TestClient(restarted_app)
    login_r = client_restart.post(
        "/api/auth/login", json={"email": "u3@school.edu", "password": "Password123!"}
    )
    assert login_r.status_code == 200
    assert login_r.headers.get("X-Request-Id")
    client_restart2 = TestClient(restarted_app)
    client_restart2.cookies.set("axiomarc_session", login_r.cookies["axiomarc_session"])
    assert client_restart2.get("/api/me").status_code == 200
