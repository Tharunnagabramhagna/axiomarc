"""Tests for extraction confirmation, attempt lifecycle, save/resume, and ownership."""

from fastapi.testclient import TestClient


def test_unconfirmed_ai_extraction_cannot_be_verified(client: TestClient) -> None:
    created = client.post(
        "/api/attempts",
        headers={"X-User-Id": "student-1"},
        json={
            "mode": "private",
            "problemText": "Solve 2x + 3 = 11",
            "equations": ["2x+3=11"],
            "lines": ["2x+3=11", "2x=14"],
            "fromExtraction": True,
        },
    )

    assert created.status_code == 201
    body = created.json()
    assert body["confirmationStatus"] == "awaiting_confirmation"
    assert body["isConfirmed"] is False

    check_resp = client.post(
        f"/api/attempts/{body['id']}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ["2x+3=11", "2x=14"], "language": "en"},
    )
    assert check_resp.status_code == 409
    assert check_resp.json()["error"]["code"] == "CONFIRMATION_REQUIRED"


def test_student_can_correct_confirm_and_reuse_for_checks(client: TestClient) -> None:
    created = client.post(
        "/api/attempts",
        headers={"X-User-Id": "student-1"},
        json={
            "mode": "class",
            "assignmentId": "assign-10",
            "problemText": "Solve 2x + 3 = 17",  # OCR misread 11 as 17
            "equations": ["2x+3=17"],
            "lines": ["2x+3=17", "2x=14"],
            "fromExtraction": True,
        },
    )
    attempt_id = created.json()["id"]

    # Student corrects the problem statement, equation, and working and confirms
    confirmed = client.post(
        f"/api/attempts/{attempt_id}/confirm",
        headers={"X-User-Id": "student-1"},
        json={
            "problemText": "Solve 2x + 3 = 11",
            "equations": ["2x+3=11"],
            "lines": ["2x+3=11", "2x=14"],
            "language": "en",
        },
    )
    assert confirmed.status_code == 200
    conf_body = confirmed.json()
    assert conf_body["confirmationStatus"] == "confirmed"
    assert conf_body["isConfirmed"] is True
    assert conf_body["problemText"] == "Solve 2x + 3 = 11"
    assert conf_body["extractedProblemText"] == "Solve 2x + 3 = 17"

    # Subsequent checks succeed and track attemptCount / hintProgress
    check_resp = client.post(
        f"/api/attempts/{attempt_id}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ["2x+3=11", "2x=14"], "language": "en"},
    )
    assert check_resp.status_code == 200
    assert check_resp.json()["attemptCount"] == 1
    assert check_resp.json()["hintProgress"] == 1


def test_save_resume_and_language_switch_preserve_progress(client: TestClient) -> None:
    created = client.post(
        "/api/attempts",
        headers={"X-User-Id": "student-1"},
        json={
            "mode": "private",
            "problemText": "Solve 2x + 3 = 11",
            "equations": ["2x+3=11"],
            "lines": ["2x+3=11"],
        },
    )
    attempt_id = created.json()["id"]

    client.post(
        f"/api/attempts/{attempt_id}/confirm",
        headers={"X-User-Id": "student-1"},
        json={
            "problemText": "Solve 2x + 3 = 11",
            "equations": ["2x+3=11"],
            "lines": ["2x+3=11", "2x=14"],
        },
    )
    client.post(
        f"/api/attempts/{attempt_id}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ["2x+3=11", "2x=14"], "language": "en"},
    )

    # Switch language to Hindi and save draft
    patched = client.patch(
        f"/api/attempts/{attempt_id}",
        headers={"X-User-Id": "student-1"},
        json={"language": "hi"},
    )
    assert patched.status_code == 200
    patch_body = patched.json()
    assert patch_body["language"] == "hi"
    assert patch_body["attemptCount"] == 1
    assert patch_body["hintProgress"] == 1
    assert patch_body["isConfirmed"] is True

    # Resume attempt and verify state is preserved
    resumed = client.get(
        f"/api/attempts/{attempt_id}",
        headers={"X-User-Id": "student-1"},
    )
    assert resumed.status_code == 200
    assert resumed.json()["attemptCount"] == 1
    assert resumed.json()["language"] == "hi"

    # Submit attempt; further edits are blocked
    submitted = client.post(
        f"/api/attempts/{attempt_id}/submit",
        headers={"X-User-Id": "student-1"},
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "submitted"

    edit_after_submit = client.patch(
        f"/api/attempts/{attempt_id}",
        headers={"X-User-Id": "student-1"},
        json={"language": "en"},
    )
    assert edit_after_submit.status_code == 409
    assert edit_after_submit.json()["error"]["code"] == "ATTEMPT_ALREADY_SUBMITTED"


def test_history_separates_class_and_private_and_enforces_ownership(
    client: TestClient,
) -> None:
    # Student 1 creates one class attempt and one private attempt
    class_attempt = client.post(
        "/api/attempts",
        headers={"X-User-Id": "student-1"},
        json={"mode": "class", "assignmentId": "a-1", "problemText": "Q1"},
    ).json()
    private_attempt = client.post(
        "/api/attempts",
        headers={"X-User-Id": "student-1"},
        json={"mode": "private", "problemText": "Private Q"},
    ).json()

    class_hist = client.get(
        "/api/history?mode=class",
        headers={"X-User-Id": "student-1"},
    )
    private_hist = client.get(
        "/api/history?mode=private",
        headers={"X-User-Id": "student-1"},
    )
    assert [item["id"] for item in class_hist.json()["items"]] == [class_attempt["id"]]
    assert [item["id"] for item in private_hist.json()["items"]] == [private_attempt["id"]]

    # Another student cannot access student-1's attempt
    other_student = client.get(
        f"/api/attempts/{private_attempt['id']}",
        headers={"X-User-Id": "student-2", "X-User-Role": "student"},
    )
    assert other_student.status_code == 403
    assert other_student.json()["error"]["code"] == "FORBIDDEN"

    # Teachers cannot access a student's Private Practice attempt
    teacher = client.get(
        f"/api/attempts/{private_attempt['id']}",
        headers={"X-User-Id": "teacher-1", "X-User-Role": "teacher"},
    )
    assert teacher.status_code == 403
    assert teacher.json()["error"]["code"] == "FORBIDDEN"

    # Teacher's own history does not expose student-1's private practice
    teacher_hist = client.get(
        "/api/history?mode=private",
        headers={"X-User-Id": "teacher-1", "X-User-Role": "teacher"},
    )
    assert teacher_hist.status_code == 200
    assert teacher_hist.json()["items"] == []
