"""Reusable staged load, stress, and soak test runner for AxiomArc on disposable infrastructure.

Usage:
  .venv\\Scripts\\python.exe tests/load/load_test.py --stages 10,50,100,250 --rounds-per-vu 4 --soak-seconds 10
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time

import httpx
from sqlalchemy import select

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.core.config import Settings  # noqa: E402
from backend.core.rate_limit import get_rate_limiter  # noqa: E402
from backend.core.security import (  # noqa: E402
    generate_session_token,
    hash_password,
    hash_session_token,
)
from backend.dependencies import _build_session_factory, get_session_factory  # noqa: E402
from backend.main import create_app  # noqa: E402
from database.models import (  # noqa: E402
    Assignment,
    Attempt,
    Class,
    Membership,
    Question,
    Session as DbSession,
    StepCheck,
    User,
)


def _current_rss_mb() -> float:
    """Measure process RSS in MiB across Windows/POSIX without external dependencies."""
    if os.name == "nt":
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        handle = kernel32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return round(counters.WorkingSetSize / (1024 * 1024), 2)
    try:
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(usage / 1024.0, 2)
    except Exception:
        return 0.0


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((p / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 2)


@dataclass
class WorkloadResult:
    workload: str
    virtual_users: int
    total_requests: int
    duration_s: float
    rps: float
    success_ops_sec: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    expected_reject_pct: float
    unexpected_err_pct: float
    health_p95_ms: float
    cpu_delta_s: float
    rss_mb: float


async def _measure_workload(
    *,
    name: str,
    vus: int,
    coros: list,
    health_coro,
    expected_statuses: set[int],
) -> WorkloadResult:
    health_times: list[float] = []

    async def _poll_health(stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            t0 = time.perf_counter()
            r = await health_coro()
            if r.status_code == 200:
                health_times.append((time.perf_counter() - t0) * 1000)
            await asyncio.sleep(0.05)

    stop = asyncio.Event()
    poller = asyncio.create_task(_poll_health(stop))
    cpu0 = time.process_time()
    t_start = time.perf_counter()
    results = await asyncio.gather(*coros, return_exceptions=True)
    duration_s = max(0.001, time.perf_counter() - t_start)
    cpu_delta_s = round(time.process_time() - cpu0, 3)
    stop.set()
    await poller

    latencies: list[float] = []
    ok_count = 0
    expected_rej = 0
    unexpected = 0
    for item in results:
        if isinstance(item, Exception):
            unexpected += 1
            continue
        status_code, ms = item
        latencies.append(ms)
        if 200 <= status_code < 300:
            ok_count += 1
        elif status_code in expected_statuses:
            expected_rej += 1
        else:
            unexpected += 1

    latencies.sort()
    health_times.sort()
    total = len(results)
    return WorkloadResult(
        workload=name,
        virtual_users=vus,
        total_requests=total,
        duration_s=round(duration_s, 3),
        rps=round(total / duration_s, 2),
        success_ops_sec=round(ok_count / duration_s, 2),
        p50_ms=round(statistics.median(latencies), 2) if latencies else 0.0,
        p95_ms=_percentile(latencies, 95),
        p99_ms=_percentile(latencies, 99),
        expected_reject_pct=round((expected_rej / max(1, total)) * 100, 2),
        unexpected_err_pct=round((unexpected / max(1, total)) * 100, 2),
        health_p95_ms=_percentile(health_times, 95),
        cpu_delta_s=cpu_delta_s,
        rss_mb=_current_rss_mb(),
    )


async def run_suite(stages: list[int], rounds_per_vu: int, soak_seconds: int) -> dict[str, object]:
    tmp_dir = tempfile.mkdtemp(prefix="axiomarc_load_")
    db_file = Path(tmp_dir) / "load.db"
    settings = Settings(
        app_env="development",
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://testserver"],
        rate_limit_enabled=False,
    )
    app = create_app(settings=settings)
    sf = get_session_factory(settings)

    max_vu = max(stages)
    pw_hash = hash_password("LoadPass123!")
    expires = datetime.now(timezone.utc) + timedelta(hours=12)

    teacher_cookies: list[str] = []
    student_cookies: list[str] = []
    student_emails: list[str] = []
    attempt_ids: list[str] = []

    with sf() as db:
        teachers = [
            User(email=f"lt{i}@school.edu", password_hash=pw_hash, role="teacher", name=f"LT{i}")
            for i in range(max(10, min(50, max_vu)))
        ]
        students = [
            User(email=f"ls{i}@school.edu", password_hash=pw_hash, role="student", name=f"LS{i}")
            for i in range(max_vu)
        ]
        db.add_all(teachers + students)
        db.flush()

        sessions = []
        for t in teachers:
            tok = generate_session_token()
            sessions.append(DbSession(user_id=t.id, token_hash=hash_session_token(tok), expires_at=expires))
            teacher_cookies.append(tok)
        for s in students:
            tok = generate_session_token()
            sessions.append(DbSession(user_id=s.id, token_hash=hash_session_token(tok), expires_at=expires))
            student_cookies.append(tok)
            student_emails.append(s.email)
        db.add_all(sessions)

        base_room = Class(
            teacher_id=teachers[0].id,
            public_id="load-room-1",
            name="Load Algebra",
            join_code="ARCLOAD100",
            max_students=1000,
            enrollment_open=True,
        )
        db.add(base_room)
        db.flush()

        assign = Assignment(
            class_id=base_room.id,
            public_id="load-assign-1",
            title="Load Quadratics",
            status="published",
            version=1,
        )
        db.add(assign)
        db.flush()
        q1 = Question(assignment_id=assign.id, prompt="x^2 - 5x + 6 = 0", answer_key="")
        db.add(q1)
        db.flush()

        for s in students:
            db.add(Membership(class_id=base_room.id, student_id=s.id))
            aid = f"load-att-{s.id}"
            attempt_ids.append(aid)
            att = Attempt(
                public_id=aid,
                student_id=s.id,
                mode="assignment",
                assignment_id=assign.id,
                question_id=q1.id,
                confirmation_status="confirmed",
                confirmed_problem_text="x^2 - 5x + 6 = 0",
                confirmed_equations_json='["x^2 - 5x + 6 = 0"]',
                confirmed_lines_json='["(x - 2)(x - 3) = 0"]',
            )
            db.add(att)
        db.commit()

        # Seed a few misconceptions for analytics queries
        first_att_id = db.scalar(select(Attempt.id).where(Attempt.public_id == attempt_ids[0]))
        if first_att_id is not None:
            db.add(
                StepCheck(
                    attempt_id=first_att_id,
                    request_id="seed-misc-1",
                    step_number=1,
                    submitted_step="2x=14",
                    is_correct=False,
                    misconception_category="SIGN_ERROR",
                )
            )
            db.commit()

    report_rows: list[dict[str, object]] = []
    max_safe_vu = 0

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        timeout=30.0,
    ) as ac:
        async def _health():
            return await ac.get("/api/health")

        async def _timed(method: str, url: str, cookie: str | None = None, json_body=None):
            t0 = time.perf_counter()
            hdrs = {"Cookie": f"axiomarc_session={cookie}"} if cookie else {}
            r = await ac.request(method, url, headers=hdrs, json=json_body)
            return r.status_code, (time.perf_counter() - t0) * 1000

        for vu in stages:
            # Create one fresh 100-seat join room per stage for high-contention enrollment
            join_resp = await ac.post(
                "/api/classes",
                headers={"Cookie": f"axiomarc_session={teacher_cookies[0]}"},
                json={"name": f"Join Stage {vu}", "maxStudents": 100},
            )
            stage_code = join_resp.json()["code"]

            workloads = [
                (
                    "read_classes",
                    [
                        _timed("GET", "/api/classes", student_cookies[i % vu])
                        for i in range(vu * rounds_per_vu)
                    ],
                    set(),
                ),
                (
                    "create_class",
                    [
                        _timed(
                            "POST",
                            "/api/classes",
                            teacher_cookies[i % len(teacher_cookies)],
                            {"name": f"Load Class {vu}-{i}", "maxStudents": 200},
                        )
                        for i in range(vu)
                    ],
                    set(),
                ),
                (
                    "high_contention_join",
                    [
                        _timed(
                            "POST",
                            "/api/classes/join",
                            student_cookies[i],
                            {"code": stage_code},
                        )
                        for i in range(vu)
                    ],
                    {409},
                ),
                (
                    "auth_login",
                    [
                        _timed(
                            "POST",
                            "/api/auth/login",
                            None,
                            {"email": student_emails[i], "password": "LoadPass123!"},
                        )
                        for i in range(min(vu, 50))
                    ],
                    set(),
                ),
                (
                    "assignment_read",
                    [
                        _timed(
                            "POST",
                            "/api/attempts/task",
                            student_cookies[i % vu],
                            {"task": "load-assign-1:0"},
                        )
                        for i in range(vu * 2)
                    ],
                    set(),
                ),
                (
                    "math_check",
                    [
                        _timed(
                            "POST",
                            f"/api/attempts/{attempt_ids[i % vu]}/check",
                            student_cookies[i % vu],
                            {
                                "request_id": f"ld-{vu}-{i}",
                                "lines": ["(x - 2)(x - 3) = 0", "x = 2 or x = 3"],
                                "language": "en",
                                "isFinal": True,
                            },
                        )
                        for i in range(min(vu * 2, 120))
                    ],
                    set(),
                ),
                (
                    "teacher_insights",
                    [
                        _timed(
                            "GET",
                            "/api/classes/load-room-1/insights?language=en",
                            teacher_cookies[0],
                        )
                        for _ in range(vu)
                    ],
                    set(),
                ),
                (
                    "mixed_traffic",
                    [
                        (
                            _timed("GET", "/api/classes", student_cookies[i % vu])
                            if i % 4 != 0
                            else _timed(
                                "POST",
                                f"/api/attempts/{attempt_ids[i % vu]}/check",
                                student_cookies[i % vu],
                                {
                                    "request_id": f"mix-{vu}-{i}",
                                    "lines": ["(x - 2)(x - 3) = 0"],
                                    "language": "en",
                                },
                            )
                        )
                        for i in range(vu * 2)
                    ],
                    set(),
                ),
            ]

            stage_failed = False
            for w_name, coros, exp_codes in workloads:
                res = await _measure_workload(
                    name=w_name,
                    vus=len(coros) if w_name == "auth_login" else vu,
                    coros=coros,
                    health_coro=_health,
                    expected_statuses=exp_codes,
                )
                report_rows.append(res.__dict__)
                if res.unexpected_err_pct > 2.0:
                    stage_failed = True
            if stage_failed:
                break
            max_safe_vu = vu

        # Bounded soak test: mixed reads & checks for soak_seconds at 20 concurrent workers
        soak_latencies: list[float] = []
        soak_errors = 0
        soak_total = 0
        soak_end = time.perf_counter() + soak_seconds
        soak_rss_start = _current_rss_mb()

        async def _soak_worker(wid: int) -> None:
            nonlocal soak_errors, soak_total
            idx = 0
            while time.perf_counter() < soak_end:
                st, ms = await _timed("GET", "/api/classes", student_cookies[(wid + idx) % len(student_cookies)])
                soak_latencies.append(ms)
                soak_total += 1
                if st >= 500:
                    soak_errors += 1
                if idx % 3 == 0:
                    st2, ms2 = await _timed(
                        "POST",
                        f"/api/attempts/{attempt_ids[wid % len(attempt_ids)]}/check",
                        student_cookies[wid % len(attempt_cookies := student_cookies)],
                        {
                            "request_id": f"soak-{wid}-{idx}",
                            "lines": ["(x - 2)(x - 3) = 0"],
                            "language": "en",
                        },
                    )
                    soak_latencies.append(ms2)
                    soak_total += 1
                    if st2 >= 500:
                        soak_errors += 1
                idx += 1
                await asyncio.sleep(random.uniform(0.01, 0.03))

        await asyncio.gather(*[_soak_worker(w) for w in range(min(20, max_vu))])
        soak_latencies.sort()
        soak_summary = {
            "duration_s": soak_seconds,
            "workers": min(20, max_vu),
            "requests": soak_total,
            "unexpected_5xx": soak_errors,
            "p50_ms": round(statistics.median(soak_latencies), 2) if soak_latencies else 0.0,
            "p95_ms": _percentile(soak_latencies, 95),
            "rss_start_mb": soak_rss_start,
            "rss_end_mb": _current_rss_mb(),
        }

    _build_session_factory.cache_clear()
    get_rate_limiter().reset()
    return {
        "max_tested_vu": max_safe_vu,
        "workloads": report_rows,
        "soak": soak_summary,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="AxiomArc staged load/stress/soak test")
    parser.add_argument("--stages", default="10,50,100,250", help="Comma-separated VU stages")
    parser.add_argument("--rounds-per-vu", type=int, default=3)
    parser.add_argument("--soak-seconds", type=int, default=6)
    args = parser.parse_args()
    stages = [int(x.strip()) for x in args.stages.split(",") if x.strip()]
    summary = asyncio.run(run_suite(stages, args.rounds_per_vu, args.soak_seconds))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
