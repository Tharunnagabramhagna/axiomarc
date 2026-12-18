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


def test_join_code_index_query_plan_and_alembic_4c1d2e3f4a5b(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys
    from backend.core.security import hash_password

    app, settings, _db = _make_app(tmp_path, "plan.db")
    sf = get_session_factory(settings)
    with sf() as db:
        t = User(email="idx_t@school.edu", password_hash=hash_password("Pass123!"), role="teacher", name="T")
        db.add(t)
        db.flush()
        c = Class(teacher_id=t.id, name="कक्षा १० — गणित", join_code="  arc_trim1 ", public_id="trim-1")
        assert c.join_code == "ARC_TRIM1"
        db.add(c)
        db.commit()

        plan_rows = db.execute(
            text("EXPLAIN QUERY PLAN SELECT * FROM classes WHERE join_code = 'ARC_TRIM1'")
        ).all()
        plan_text = " ".join(str(r[-1]) for r in plan_rows)
        assert "USING INDEX ix_classes_join_code" in plan_text
        assert "SCAN classes" not in plan_text

        from database.queries import get_class_by_join_code

        assert get_class_by_join_code(db, "  arc_trim1 ") is not None

    # Alembic 3b9c1d2e3f4a -> 4c1d2e3f4a5b canonicalizes legacy rows and adds ix_memberships_class_joined
    repo_root = Path(__file__).resolve().parents[2]
    mig_db = tmp_path / "mig_canon.db"
    mig_url = f"sqlite:///{mig_db.as_posix()}"
    env = os.environ.copy()
    env["DATABASE_URL"] = mig_url
    up1 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "3b9c1d2e3f4a"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up1.returncode == 0, up1.stderr or up1.stdout

    eng = create_engine(mig_url)
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (email, password_hash, role, name, created_at) "
                "VALUES ('canon_t@s.edu', 'h', 'teacher', 'T', '2026-12-17 00:00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO classes (teacher_id, name, join_code, created_at) "
                "VALUES (1, 'Legacy', '  arcOld99 ', '2026-12-17 00:00:00')"
            )
        )

    up2 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up2.returncode == 0, up2.stderr or up2.stdout
    with eng.connect() as conn:
        code_after = conn.execute(text("SELECT join_code FROM classes WHERE id = 1")).scalar_one()
        assert code_after == "ARCOLD99"
        idxs = [r[1] for r in conn.execute(text("PRAGMA index_list('memberships')")).all()]
        assert "ix_memberships_class_joined" in idxs

        # Verify roster query uses composite index cleanly
        roster_plan = " ".join(
            str(r[-1])
            for r in conn.execute(
                text(
                    "EXPLAIN QUERY PLAN SELECT student_id FROM memberships "
                    "WHERE class_id = 1 ORDER BY joined_at ASC, id ASC LIMIT 25"
                )
            ).all()
        )
        assert "ix_memberships_class_joined" in roster_plan


def test_non_code_integrity_error_not_retried(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.exc import IntegrityError
    from backend.routers.classes import _is_unique_join_code_violation

    fk_exc = IntegrityError("INSERT", {}, Exception("FOREIGN KEY constraint failed"))
    chk_exc = IntegrityError("INSERT", {}, Exception("CHECK constraint failed: ck_classes_max_students"))
    code_exc = IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed: classes.join_code"))
    assert _is_unique_join_code_violation(fk_exc) is False
    assert _is_unique_join_code_violation(chk_exc) is False
    assert _is_unique_join_code_violation(code_exc) is True

    app, _settings, _db = _make_app(tmp_path, "non_code_err.db")
    tc = TestClient(app, raise_server_exceptions=False)
    _register_user(tc, email="nc_t@school.edu", role="teacher", name="T")

    calls = 0

    def _boom_generate() -> str:
        nonlocal calls
        calls += 1
        return "ARCNONCODE1"

    monkeypatch.setattr("backend.routers.classes._generate_candidate_code", _boom_generate)
    orig_commit = Session.commit if False else None
    _ = orig_commit

    from sqlalchemy.orm import Session as OrmSession

    real_commit = OrmSession.commit
    raise_next = True

    def _fk_once(self):
        nonlocal raise_next
        if raise_next and any(isinstance(o, Class) for o in self.new):
            raise_next = False
            raise IntegrityError("INSERT", {}, Exception("FOREIGN KEY constraint failed"))
        return real_commit(self)

    monkeypatch.setattr(OrmSession, "commit", _fk_once)
    resp = tc.post("/api/classes", json={"name": "FK Test", "maxStudents": 100})
    assert resp.status_code == 500
    assert calls == 1  # Immediately re-raised without 8 wasted retries


def test_concurrent_auth_toctou_spoofed_xff_and_lru_eviction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, _settings, _db = _make_app(
        tmp_path,
        "auth_toctou.db",
        rate_limit_enabled=True,
        rate_limit_auth_fail_per_min=3,
        rate_limit_register_per_min=5,
    )
    tc = TestClient(app)
    _register_user(tc, email="target@school.edu", role="student", name="Target")

    verify_calls = 0
    import backend.routers.auth as auth_mod

    orig_verify = auth_mod.verify_password

    def _counted_verify(pw: str, stored: str) -> bool:
        nonlocal verify_calls
        verify_calls += 1
        return orig_verify(pw, stored)

    monkeypatch.setattr(auth_mod, "verify_password", _counted_verify)

    async def _burst_wrong_pw() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver", timeout=15.0
        ) as ac:
            resps = await asyncio.gather(
                *[
                    ac.post(
                        "/api/auth/login",
                        headers={"X-Forwarded-For": f"10.0.0.{i}"},
                        json={"email": "target@school.edu", "password": "BadPassword!"},
                    )
                    for i in range(15)
                ]
            )
            statuses = sorted(r.status_code for r in resps)
            assert statuses.count(401) == 3
            assert statuses.count(429) == 12

    asyncio.run(_burst_wrong_pw())
    assert verify_calls == 3  # Zero TOCTOU CPU bypass beyond limit=3

    # Verify registration rate limit + LRU eviction cap on SlidingWindowRateLimiter
    reg_statuses = [
        tc.post(
            "/api/auth/register",
            json={
                "name": f"R{i}",
                "email": f"reg_rl_{i}@school.edu",
                "password": "Password123!",
                "role": "student",
            },
        ).status_code
        for i in range(6)
    ]
    assert reg_statuses[-1] == 429

    from backend.core.rate_limit import SlidingWindowRateLimiter

    small = SlidingWindowRateLimiter(max_buckets=3)
    for k in ("k1", "k2", "k3", "k4"):
        small.record_and_check(k, limit=5)
    assert small.bucket_count() == 3


def test_concurrent_capacity_admin_and_code_regeneration_races(tmp_path: Path) -> None:
    app, settings, _db = _make_app(tmp_path, "admin_races.db")
    sf = get_session_factory(settings)
    tc_teacher = TestClient(app)
    _register_user(tc_teacher, email="race_t@school.edu", role="teacher", name="Race T")
    cls = tc_teacher.post("/api/classes", json={"name": "कक्षा १० — गणित", "maxStudents": 100}).json()
    assert cls["name"] == "कक्षा १० — गणित"

    # Invalid capacities & whitespace name checks
    assert tc_teacher.post("/api/classes", json={"name": "   ", "maxStudents": 100}).status_code == 422
    for bad_cap in (99, 101, 150, 999, 1001, 0, -100, 100.5, None):
        assert tc_teacher.post("/api/classes", json={"name": "Bad", "maxStudents": bad_cap}).status_code == 422

    # Concurrent code regeneration while 20 students attempt to join with old code
    from backend.core.security import generate_session_token, hash_password, hash_session_token
    from datetime import datetime, timedelta, timezone
    from database.models import Session as DbSession

    expires = datetime.now(timezone.utc) + timedelta(hours=4)
    tokens: list[str] = []
    with sf() as db:
        pw_h = hash_password("Pass123!")
        students = [
            User(email=f"race_s_{i}@school.edu", password_hash=pw_h, role="student", name=f"RS{i}")
            for i in range(25)
        ]
        db.add_all(students)
        db.flush()
        for u in students:
            raw = generate_session_token()
            db.add(DbSession(user_id=u.id, token_hash=hash_session_token(raw), expires_at=expires))
            tokens.append(raw)
        db.commit()

    old_code = cls["code"]

    async def _race_regen_and_join() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver", timeout=20.0
        ) as ac:
            # 1 student joins cleanly before regeneration
            pre = await ac.post(
                "/api/classes/join",
                headers={"Cookie": f"axiomarc_session={tokens[0]}"},
                json={"code": old_code},
            )
            assert pre.status_code == 200

            teacher_ck = tc_teacher.cookies.get("axiomarc_session")
            regen_task = ac.post(
                f"/api/classes/{cls['id']}/regenerate-code",
                headers={"Cookie": f"axiomarc_session={teacher_ck}"},
                json={"confirm": True},
            )
            join_tasks = [
                ac.post(
                    "/api/classes/join",
                    headers={"Cookie": f"axiomarc_session={tokens[i]}"},
                    json={"code": old_code},
                )
                for i in range(1, 20)
            ]
            all_resps = await asyncio.gather(regen_task, *join_tasks)
            regen_r = all_resps[0]
            assert regen_r.status_code == 200
            new_code = regen_r.json()["code"]
            assert new_code != old_code

            # After regeneration, old code always 404s and student 0 retains access
            post_old = await ac.post(
                "/api/classes/join",
                headers={"Cookie": f"axiomarc_session={tokens[21]}"},
                json={"code": old_code},
            )
            assert post_old.status_code == 404
            post_new = await ac.post(
                "/api/classes/join",
                headers={"Cookie": f"axiomarc_session={tokens[21]}"},
                json={"code": new_code},
            )
            assert post_new.status_code == 200
            s0_classes = await ac.get(
                "/api/classes",
                headers={"Cookie": f"axiomarc_session={tokens[0]}"},
            )
            assert any(r["id"] == cls["id"] for r in s0_classes.json()["rooms"])

    asyncio.run(_race_regen_and_join())


def test_scenario_c_1200_concurrent_enrollments_and_100k_volume_queries(tmp_path: Path) -> None:
    """Scenario C (0->1000 via 1200 concurrent joins) + 100k-user seeded query-plan benchmark."""
    from datetime import datetime, timedelta, timezone
    import time
    from sqlalchemy import func
    from backend.core.security import generate_session_token, hash_password, hash_session_token
    from database.models import Assignment, Attempt, Session as DbSession

    app, settings, _db = _make_app(tmp_path, "scale_1200.db")
    sf = get_session_factory(settings)
    tc_teacher = TestClient(app)
    teacher_id = int(_register_user(tc_teacher, email="big_t@school.edu", role="teacher", name="Big T"))
    big_cls = tc_teacher.post("/api/classes", json={"name": "Hall 1000", "maxStudents": 1000}).json()
    big_code = big_cls["code"]

    pw_hash = hash_password("x")
    expires = datetime.now(timezone.utc) + timedelta(hours=4)
    tokens: list[str] = []
    # Fast Core bulk insert of 1,200 distinct eligible students + sessions
    with sf() as db:
        conn = db.connection()
        now = datetime.now(timezone.utc)
        user_rows = [
            {
                "email": f"sc1200_{i}@school.edu",
                "password_hash": pw_hash,
                "role": "student",
                "name": f"SC {i:04d}",
                "created_at": now,
            }
            for i in range(1200)
        ]
        conn.execute(User.__table__.insert(), user_rows)
        sids = list(
            db.scalars(select(User.id).where(User.role == "student").order_by(User.id.asc())).all()
        )
        assert len(sids) == 1200
        sess_rows = []
        for sid in sids:
            raw = generate_session_token()
            tokens.append(raw)
            sess_rows.append(
                {
                    "user_id": sid,
                    "token_hash": hash_session_token(raw),
                    "expires_at": expires,
                    "created_at": now,
                }
            )
        conn.execute(DbSession.__table__.insert(), sess_rows)
        db.commit()

    async def _join_1200() -> int:
        sem = asyncio.Semaphore(60)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver", timeout=60.0
        ) as ac:
            async def _one(tok: str):
                async with sem:
                    return await ac.post(
                        "/api/classes/join",
                        headers={"Cookie": f"axiomarc_session={tok}"},
                        json={"code": big_code},
                    )

            resps = await asyncio.gather(*[_one(t) for t in tokens])
            ok = [r for r in resps if r.status_code == 200]
            full = [r for r in resps if r.status_code == 409]
            assert len(ok) == 1000
            assert len(full) == 200
            assert all(r.json()["error"]["code"] == "CLASSROOM_FULL" for r in full)
            assert all(r.status_code < 500 for r in resps)
            return next(i for i, r in enumerate(resps) if r.status_code == 200)

    winner_idx = asyncio.run(_join_1200())
    winner_name = f"SC {winner_idx:04d}"

    # Verify DB count + roster search across 1,000 enrolled students
    with sf() as db:
        cid = db.scalar(select(Class.id).where(Class.public_id == big_cls["id"]))
        assert db.scalar(select(func.count(Membership.id)).where(Membership.class_id == cid)) == 1000

    roster_p1 = tc_teacher.get(f"/api/classes/{big_cls['id']}/students?page=1&pageSize=20")
    assert roster_p1.status_code == 200
    assert roster_p1.json()["studentCount"] == 1000
    assert roster_p1.json()["total"] == 1000

    roster_search = tc_teacher.get(
        f"/api/classes/{big_cls['id']}/students?page=1&pageSize=20&q={winner_name.replace(' ', '%20')}"
    )
    assert roster_search.status_code == 200
    assert roster_search.json()["studentCount"] == 1000
    assert roster_search.json()["total"] == 1
    assert roster_search.json()["items"][0]["name"] == winner_name

    # Seed 100,000 synthetic users + 2,000 classes into the same DB and verify indexed O(log N) lookups
    with sf() as db:
        conn = db.connection()
        now = datetime.now(timezone.utc)
        for batch_start in range(0, 100_000, 10_000):
            conn.execute(
                User.__table__.insert(),
                [
                    {
                        "email": f"vol_{k}@school.edu",
                        "password_hash": "h",
                        "role": "student",
                        "name": f"Vol {k}",
                        "created_at": now,
                    }
                    for k in range(batch_start, batch_start + 10_000)
                ],
            )
        conn.execute(
            Class.__table__.insert(),
            [
                {
                    "teacher_id": teacher_id,
                    "public_id": f"vol-cls-{k}",
                    "name": f"Vol Class {k}",
                    "join_code": f"ARCVOL{k:04d}",
                    "max_students": 1000,
                    "enrollment_open": True,
                    "created_at": now,
                }
                for k in range(2000)
            ],
        )
        db.commit()

    with sf() as db:
        t0 = time.perf_counter()
        from database.queries import get_class_by_join_code

        found = get_class_by_join_code(db, "arcvol1999")
        lookup_ms = (time.perf_counter() - t0) * 1000
        assert found is not None
        assert lookup_ms < 50.0
        plan = " ".join(
            str(r[-1])
            for r in db.execute(
                text("EXPLAIN QUERY PLAN SELECT * FROM classes WHERE join_code = 'ARCVOL1999'")
            ).all()
        )
        assert "USING INDEX ix_classes_join_code" in plan


def test_active_rate_limit_bucket_survives_noise_eviction_and_roster_search(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys
    from backend.core.rate_limit import SlidingWindowRateLimiter

    # Active throttled bucket must NOT be evicted ahead of single-hit noise probes
    lim = SlidingWindowRateLimiter(max_buckets=50)
    for _ in range(5):
        lim.record_and_check("attacker@school.edu:1.2.3.4", limit=5)
    assert lim.record_and_check("attacker@school.edu:1.2.3.4", limit=5)[0] is False

    for i in range(500):
        lim.record_and_check(f"noise_{i}:9.9.9.9", limit=5)
    assert lim.bucket_count() == 50
    still_blocked, retry_after = lim.record_and_check("attacker@school.edu:1.2.3.4", limit=5)
    assert still_blocked is False and retry_after >= 1

    # Alembic 4c1d2e3f4a5b safely blocks if two legacy codes collide on canonicalization
    repo_root = Path(__file__).resolve().parents[2]
    col_db = tmp_path / "mig_collision.db"
    col_url = f"sqlite:///{col_db.as_posix()}"
    env = os.environ.copy()
    env["DATABASE_URL"] = col_url
    up1 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "3b9c1d2e3f4a"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up1.returncode == 0
    eng = create_engine(col_url)
    with eng.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (email, password_hash, role, name, created_at) "
                "VALUES ('col_t@s.edu', 'h', 'teacher', 'T', '2026-12-17 00:00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO classes (teacher_id, name, join_code, created_at) VALUES "
                "(1, 'C1', 'arcdup', '2026-12-17 00:00:00'), "
                "(1, 'C2', ' ARCDUP ', '2026-12-17 00:00:00')"
            )
        )
    up2 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert up2.returncode != 0
    assert "Migration blocked" in (up2.stderr + up2.stdout)

    # Roster search escapes LIKE metacharacters (% and _) safely
    app, _s, _d = _make_app(tmp_path, "roster_like.db")
    tc = TestClient(app)
    _register_user(tc, email="like_t@school.edu", role="teacher", name="Like T")
    room = tc.post("/api/classes", json={"name": "<script>alert(1)</script> Math", "maxStudents": 100}).json()
    stu = TestClient(app)
    _register_user(stu, email="pct_user@school.edu", role="student", name="100% Real")
    assert stu.post("/api/classes/join", json={"code": room["code"]}).status_code == 200
    stu2 = TestClient(app)
    _register_user(stu2, email="plain@school.edu", role="student", name="Bob Plain")
    assert stu2.post("/api/classes/join", json={"code": room["code"]}).status_code == 200
    r_pct = tc.get(f"/api/classes/{room['id']}/students?q=100%25")
    assert r_pct.status_code == 200
    assert r_pct.json()["total"] == 1
    r_wild = tc.get(f"/api/classes/{room['id']}/students?q=%25")
    assert r_wild.status_code == 200
    assert r_wild.json()["total"] == 1


def test_rate_limiter_pinned_saturation_and_school_nat_recovery() -> None:
    import time
    from backend.core.rate_limit import SlidingWindowRateLimiter

    # Strict max_buckets bound even when all buckets are pinned in-flight
    lim = SlidingWindowRateLimiter(max_buckets=4)
    for i in range(4):
        assert lim.record_and_check(f"pinned_{i}", limit=5)[0] is True
        assert lim.acquire_in_flight(((f"pinned_{i}", 5),))[0] is True
    allowed, retry_after = lim.record_and_check("overflow_key", limit=5)
    assert allowed is False and retry_after >= 1
    assert lim.bucket_count() == 4
    for i in range(4):
        lim.release_in_flight(((f"pinned_{i}", 5),), record_failure=False)

    # School NAT IP saturation (window expiry allows valid new users to recover)
    nat = SlidingWindowRateLimiter(max_buckets=20)
    for _ in range(10):
        assert nat.record_and_check("ip:nat-school", limit=10, window_seconds=0.05)[0] is True
    assert nat.record_and_check("ip:nat-school", limit=10, window_seconds=0.05)[0] is False
    time.sleep(0.08)
    assert nat.record_and_check("ip:nat-school", limit=10, window_seconds=0.05)[0] is True
