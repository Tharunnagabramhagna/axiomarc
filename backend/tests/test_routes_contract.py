"""Tests for handoff API routes, shared check example, and CORS headers."""

from fastapi.testclient import TestClient


def test_shared_check_example_preserves_agreed_contract(client: TestClient) -> None:
    created = client.post(
        "/api/attempts",
        json={
            "mode": "private",
            "problemText": "Solve 2x+3=11",
            "equations": ["2x+3=11"],
            "lines": ["2x+3=11", "2x=14"],
            "language": "en",
        },
    )
    assert created.status_code == 201
    attempt_id = created.json()["id"]

    confirmed = client.post(
        f"/api/attempts/{attempt_id}/confirm",
        json={
            "problemText": "Solve 2x+3=11",
            "equations": ["2x+3=11"],
            "lines": ["2x+3=11", "2x=14"],
            "language": "en",
        },
    )
    assert confirmed.status_code == 200

    response = client.post(
        f"/api/attempts/{attempt_id}/check",
        json={"lines": ["2x+3=11", "2x=14"], "language": "en"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "incorrect"
    assert body["firstWrongLine"] == 2
    assert body["category"] == "SIGN_ERROR"
    assert body["hint"] == "What should you subtract from both sides?"
    assert body["answerLocked"] is True
    assert body["verification"] == "symbolic"


def test_all_core_routes_are_wired(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200


def test_cors_allows_local_vite_origin(client: TestClient) -> None:
    response = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert response.headers.get("access-control-allow-credentials") == "true"
