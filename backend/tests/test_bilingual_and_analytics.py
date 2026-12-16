"""Tests for bilingual EN/HI tutor responses and teacher class misconception analytics."""

from fastapi.testclient import TestClient

from backend.services.in_memory_repository import InMemoryAttemptRepository


def _submit_confirmed_check(
    client: TestClient,
    *,
    user_id: str,
    mode: str,
    lines: list[str],
    class_id: str | None = None,
    assignment_id: str | None = None,
    language: str = "en",
):
    created = client.post(
        "/api/attempts",
        headers={"X-User-Id": user_id},
        json={
            "mode": mode,
            "classId": class_id,
            "assignmentId": assignment_id,
            "problemText": "Solve 2x + 3 = 11",
            "equations": ["2x+3=11"],
            "lines": lines,
            "language": language,
        },
    )
    assert created.status_code == 201
    attempt_id = created.json()["id"]

    confirmed = client.post(
        f"/api/attempts/{attempt_id}/confirm",
        headers={"X-User-Id": user_id},
        json={
            "problemText": "Solve 2x + 3 = 11",
            "equations": ["2x+3=11"],
            "lines": lines,
            "language": language,
        },
    )
    assert confirmed.status_code == 200

    return client.post(
        f"/api/attempts/{attempt_id}/check",
        headers={"X-User-Id": user_id},
        json={"lines": lines, "language": language},
    )


def test_bilingual_en_hi_labels_explanations_and_unsupported_messages(
    client: TestClient,
) -> None:
    # Hindi incorrect step
    hi_err = _submit_confirmed_check(
        client,
        user_id="student-1",
        mode="private",
        lines=["2x+3=11", "2x=14"],
        language="hi",
    )
    assert hi_err.status_code == 200
    body = hi_err.json()
    assert body["language"] == "hi"
    assert body["category"] == "SIGN_ERROR"
    assert body["categoryLabel"] == "चिह्न त्रुटि"
    assert body["statusLabel"] == "गलत"
    assert body["verificationLabel"] == "प्रतीकात्मक (SymPy)"
    assert body["hint"] == "दोनों पक्षों से क्या घटाना चाहिए?"
    assert "घटाना" in body["explanation"]

    # Hindi unsupported step
    hi_unsup = _submit_confirmed_check(
        client,
        user_id="student-1",
        mode="private",
        lines=["sin(x) = 0", "x = 0"],
        language="hi",
    )
    assert hi_unsup.status_code == 200
    ubody = hi_unsup.json()
    assert ubody["status"] == "unverified"
    assert ubody["statusLabel"] == "असत्यापित"
    assert "समर्थित" in ubody["explanation"]


def test_class_insights_counts_distinct_students_and_suppresses_small_groups(
    client: TestClient,
    attempt_repo: InMemoryAttemptRepository,
) -> None:
    attempt_repo.register_class("class-10a", "teacher-1")

    # 3 distinct students make SIGN_ERROR in class-10a / assign-1
    # (student-1 makes it twice; must still count as 1 distinct student)
    for sid in ("student-1", "student-1", "student-2", "student-3"):
        resp = _submit_confirmed_check(
            client,
            user_id=sid,
            mode="class",
            class_id="class-10a",
            assignment_id="assign-1",
            lines=["2x+3=11", "2x=14"],
        )
        assert resp.status_code == 200

    # Only 1 student hits UNSUPPORTED_STEP -> must be suppressed (< 3)
    _submit_confirmed_check(
        client,
        user_id="student-4",
        mode="class",
        class_id="class-10a",
        assignment_id="assign-1",
        lines=["sin(x) = 0", "x = 0"],
    )

    # Private Practice errors must NEVER affect class insights
    for sid in ("student-5", "student-6", "student-7"):
        _submit_confirmed_check(
            client,
            user_id=sid,
            mode="private",
            class_id="class-10a",
            lines=["2x+3=11", "2x=14"],
        )

    insights = client.get(
        "/api/classes/class-10a/insights?assignmentId=assign-1&language=hi",
        headers={"X-User-Id": "teacher-1", "X-User-Role": "teacher"},
    )
    assert insights.status_code == 200
    data = insights.json()
    assert data["classId"] == "class-10a"
    assert data["assignmentId"] == "assign-1"
    assert data["excludesPrivatePractice"] is True

    by_cat = {item["category"]: item for item in data["counts"]}
    assert by_cat["SIGN_ERROR"]["studentCount"] == 3
    assert by_cat["SIGN_ERROR"]["suppressed"] is False
    assert by_cat["SIGN_ERROR"]["categoryLabel"] == "चिह्न त्रुटि"

    assert by_cat["UNSUPPORTED_STEP"]["suppressed"] is True
    assert by_cat["UNSUPPORTED_STEP"]["studentCount"] == 0

    # Ensure no student identifiers or working lines appear in aggregate insights
    for sid in ("student-1", "student-2", "student-3", "student-4", "student-5"):
        assert sid not in insights.text
    assert "2x=14" not in insights.text


def test_class_insights_enforces_teacher_ownership_and_role(
    client: TestClient,
    attempt_repo: InMemoryAttemptRepository,
) -> None:
    attempt_repo.register_class("class-10a", "teacher-1")

    # Student cannot view insights
    student_resp = client.get(
        "/api/classes/class-10a/insights",
        headers={"X-User-Id": "student-1", "X-User-Role": "student"},
    )
    assert student_resp.status_code == 403

    # Another teacher cannot view teacher-1's class insights
    other_teacher = client.get(
        "/api/classes/class-10a/insights",
        headers={"X-User-Id": "teacher-2", "X-User-Role": "teacher"},
    )
    assert other_teacher.status_code == 403

    # Missing class returns 404
    missing = client.get(
        "/api/classes/unknown-class/insights",
        headers={"X-User-Id": "teacher-1", "X-User-Role": "teacher"},
    )
    assert missing.status_code == 404
