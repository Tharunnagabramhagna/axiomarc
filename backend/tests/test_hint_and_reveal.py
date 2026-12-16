"""Tests for progressive EN/HI hint ladder and server-enforced answer reveal policy."""

from fastapi.testclient import TestClient


def _create_and_confirm_linear(client: TestClient, user_id: str = "student-1") -> str:
    created = client.post(
        "/api/attempts",
        headers={"X-User-Id": user_id},
        json={
            "mode": "private",
            "problemText": "Solve 2x + 3 = 11",
            "equations": ["2x+3=11"],
            "lines": ["2x+3=11"],
            "language": "en",
        },
    )
    attempt_id = created.json()["id"]
    client.post(
        f"/api/attempts/{attempt_id}/confirm",
        headers={"X-User-Id": user_id},
        json={
            "problemText": "Solve 2x + 3 = 11",
            "equations": ["2x+3=11"],
            "lines": ["2x+3=11"],
            "language": "en",
        },
    )
    return attempt_id


def test_progressive_three_attempts_and_reveal(client: TestClient) -> None:
    attempt_id = _create_and_confirm_linear(client)

    # First genuine attempt
    r1 = client.post(
        f"/api/attempts/{attempt_id}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ["2x+3=11", "2x=14"], "language": "en"},
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["attemptCount"] == 1
    assert b1["hintProgress"] == 1
    assert b1["hintLevel"] == 1
    assert b1["hint"] == "What should you subtract from both sides?"
    assert b1["answerLocked"] is True
    assert b1["hintLadderCompleted"] is False
    assert "x = 4" not in r1.text

    # Second genuine attempt (different wrong working)
    r2 = client.post(
        f"/api/attempts/{attempt_id}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ["2x+3=11", "2x=9"], "language": "en"},
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["attemptCount"] == 2
    assert b2["hintProgress"] == 2
    assert b2["hintLevel"] == 2
    assert b2["hint"] != b1["hint"]
    assert b2["answerLocked"] is True
    assert "x = 4" not in r2.text

    # Third genuine attempt completes hint ladder & reaches 3 attempts,
    # but /check itself still keeps answerLocked=True and never leaks the answer.
    r3 = client.post(
        f"/api/attempts/{attempt_id}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ["2x+3=11", "2x=10"], "language": "en"},
    )
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["attemptCount"] == 3
    assert b3["hintProgress"] == 3
    assert b3["hintLevel"] == 3
    assert b3["hintLadderCompleted"] is True
    assert b3["answerLocked"] is True
    assert "x = 4" not in r3.text

    # Explicit reveal now succeeds
    reveal = client.post(
        f"/api/attempts/{attempt_id}/reveal",
        headers={"X-User-Id": "student-1"},
    )
    assert reveal.status_code == 200
    rev_body = reveal.json()
    assert rev_body["answerLocked"] is False
    assert rev_body["finalAnswer"] == "x = 4"


def test_duplicate_submissions_do_not_count_toward_unlock(client: TestClient) -> None:
    attempt_id = _create_and_confirm_linear(client)

    for _ in range(4):
        resp = client.post(
            f"/api/attempts/{attempt_id}/check",
            headers={"X-User-Id": "student-1"},
            json={"lines": ["2x+3=11", "2x=14"], "language": "en"},
        )
        assert resp.status_code == 200
        assert resp.json()["attemptCount"] == 1
        assert resp.json()["hintProgress"] == 1

    # Early reveal must remain locked because only 1 genuine attempt was made
    reveal = client.post(
        f"/api/attempts/{attempt_id}/reveal",
        headers={"X-User-Id": "student-1"},
    )
    assert reveal.status_code == 200
    assert reveal.json()["answerLocked"] is True
    assert reveal.json()["finalAnswer"] is None


def test_early_reveal_and_direct_api_bypass_attempts_stay_locked(
    client: TestClient,
) -> None:
    attempt_id = _create_and_confirm_linear(client)

    # Attempt to spoof attemptCount / answerLocked via PATCH
    client.patch(
        f"/api/attempts/{attempt_id}",
        headers={"X-User-Id": "student-1"},
        json={"attemptCount": 99, "hintProgress": 3, "answerLocked": False, "language": "en"},
    )

    # Direct reveal bypass attempt with spoofed body
    reveal = client.post(
        f"/api/attempts/{attempt_id}/reveal",
        headers={"X-User-Id": "student-1"},
        json={"force": True, "answerLocked": False, "teacherAllowed": True},
    )
    assert reveal.status_code == 200
    body = reveal.json()
    assert body["answerLocked"] is True
    assert body["finalAnswer"] is None
    assert "x = 4" not in reveal.text

    # Another user cannot reveal student-1's attempt
    other_user = client.post(
        f"/api/attempts/{attempt_id}/reveal",
        headers={"X-User-Id": "student-2"},
    )
    assert other_user.status_code == 403


def test_language_switch_preserves_progress_and_returns_hindi_hint(
    client: TestClient,
) -> None:
    attempt_id = _create_and_confirm_linear(client)

    # Attempt 1 in English
    r1 = client.post(
        f"/api/attempts/{attempt_id}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ["2x+3=11", "2x=14"], "language": "en"},
    )
    assert r1.json()["attemptCount"] == 1
    assert r1.json()["hintProgress"] == 1

    # Re-check same lines in Hindi: progress preserved, Hindi hint returned
    r_hi = client.post(
        f"/api/attempts/{attempt_id}/check",
        headers={"X-User-Id": "student-1"},
        json={"lines": ["2x+3=11", "2x=14"], "language": "hi"},
    )
    assert r_hi.status_code == 200
    hi_body = r_hi.json()
    assert hi_body["attemptCount"] == 1
    assert hi_body["hintProgress"] == 1
    assert hi_body["hint"] == "दोनों पक्षों से क्या घटाना चाहिए?"
    assert hi_body["answerLocked"] is True
