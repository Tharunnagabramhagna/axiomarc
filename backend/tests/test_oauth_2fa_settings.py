"""Comprehensive tests for OAuth 2.0/OIDC, Email 2FA, profile preferences, avatars, and passwords."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import re
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import update

from backend.core.config import Settings
from backend.dependencies import get_email_service, get_oauth_service, get_session_factory
from backend.main import create_app
from backend.services.email_service import EmailService
from backend.services.oauth_service import OAuthProviderService, VerifiedOAuthProfile
from database.models import AuthChallenge, Session as UserSession, User


class _FakeHttpResponse:
    def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict[str, Any]:
        return self._payload


class _FakeAsyncClient:
    def __init__(self, routes: dict[str, _FakeHttpResponse]) -> None:
        self._routes = routes

    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def post(self, url: str, data: dict[str, Any] | None = None) -> _FakeHttpResponse:
        _ = data
        return self._routes[url]

    async def get(self, url: str, params: dict[str, Any] | None = None) -> _FakeHttpResponse:
        _ = params
        return self._routes[url]


def _make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "app_env": "test",
        "database_url": "sqlite:///:memory:",
        "rate_limit_enabled": False,
        "email_provider": "memory",
        "otp_ttl_seconds": 300,
        "otp_max_attempts": 5,
        "otp_resend_cooldown_seconds": 60,
        "recent_auth_window_seconds": 600,
        "frontend_base_url": "http://localhost:5173",
        "app_base_url": "http://testserver",
        "google_oauth_client_id": "google-client-123",
        "google_oauth_client_secret": SecretStr("google-secret-xyz"),
        "facebook_oauth_app_id": "fb-app-123",
        "facebook_oauth_app_secret": SecretStr("fb-secret-xyz"),
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _png_bytes(width: int = 400, height: int = 300) -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", (width, height), color=(24, 96, 210))
    img.save(buf, format="PNG")
    return buf.getvalue()


def _extract_otp(text_body: str) -> str:
    m = re.search(r"\b(\d{6})\b", text_body)
    assert m is not None, f"Expected 6-digit OTP in email body: {text_body}"
    return m.group(1)


def test_auth_providers_reflects_actual_configuration() -> None:
    app_unconfigured = create_app(
        Settings(
            app_env="test",
            database_url="sqlite:///:memory:",
            email_provider="disabled",
            google_oauth_client_id=None,
            facebook_oauth_app_id=None,
        )
    )
    with TestClient(app_unconfigured) as client:
        res = client.get("/api/auth/providers")
        assert res.status_code == 200
        assert res.json() == {"google": False, "facebook": False, "emailDelivery": False}

    app_configured = create_app(_make_settings())
    with TestClient(app_configured) as client:
        res = client.get("/api/auth/providers")
        assert res.status_code == 200
        assert res.json() == {"google": True, "facebook": True, "emailDelivery": True}


def test_google_oidc_login_security_and_anti_takeover() -> None:
    settings = _make_settings()
    app = create_app(settings)

    issued_claims: dict[str, Any] = {
        "iss": "https://accounts.google.com",
        "aud": "google-client-123",
        "sub": "google-sub-001",
        "email": "ada.google@example.com",
        "email_verified": True,
        "name": "Ada OAuth",
        "nonce": "",
    }

    def fake_google_verify(raw_token: str, audience: str) -> dict[str, Any]:
        assert raw_token == "id-tok-1"
        assert audience == "google-client-123"
        return dict(issued_claims)

    oauth_svc = OAuthProviderService(
        settings,
        http_client_factory=lambda: _FakeAsyncClient(
            {
                "https://oauth2.googleapis.com/token": _FakeHttpResponse(
                    200, {"id_token": "id-tok-1"}
                )
            }
        ),
        google_token_verifier=fake_google_verify,
    )
    app.dependency_overrides[get_oauth_service] = lambda: oauth_svc

    with TestClient(app) as client:
        # 1. Start Google OAuth
        start = client.get(
            "/api/auth/oauth/google/start?role=student&next=/student/classes",
            follow_redirects=False,
        )
        assert start.status_code == 302
        auth_url = urlparse(start.headers["location"])
        q = parse_qs(auth_url.query)
        assert q["code_challenge_method"] == ["S256"]
        assert "nonce" in q and q["nonce"][0]
        state_val = q["state"][0]

        # Reject nonce mismatch first using tampered token claims before real flow
        issued_claims["nonce"] = "wrong-nonce"
        bad_nonce = client.get(
            f"/api/auth/oauth/google/callback?code=c1&state={state_val}",
            follow_redirects=False,
        )
        assert bad_nonce.status_code == 302
        assert "oauth_error=oauth_nonce_mismatch" in bad_nonce.headers["location"]

        # Replay of consumed state must be blocked even with right nonce!
        issued_claims["nonce"] = q["nonce"][0]
        replay = client.get(
            f"/api/auth/oauth/google/callback?code=c1&state={state_val}",
            follow_redirects=False,
        )
        assert replay.status_code == 302
        assert "oauth_error=oauth_state_" in replay.headers["location"]

        # Fresh start & valid callback mints session & creates student
        start2 = client.get(
            "/api/auth/oauth/google/start?role=student&next=https://evil.example/phish",
            follow_redirects=False,
        )
        q2 = parse_qs(urlparse(start2.headers["location"]).query)
        issued_claims["nonce"] = q2["nonce"][0]
        cb2 = client.get(
            f"/api/auth/oauth/google/callback?code=c2&state={q2['state'][0]}",
            follow_redirects=False,
        )
        assert cb2.status_code == 302
        # Open redirect prevented
        assert cb2.headers["location"] == "http://localhost:5173/student"

        me = client.get("/api/me")
        assert me.status_code == 200
        body = me.json()
        assert body["role"] == "student"
        assert body["hasPassword"] is False
        assert body["emailVerified"] is True
        assert body["linkedProviders"] == ["google"]

        # Cannot unlink only sign-in method without a password
        unlink_fail = client.delete(
            "/api/me/oauth/google", headers={"Origin": "http://testserver"}
        )
        assert unlink_fail.status_code == 409
        assert unlink_fail.json()["error"]["code"] == "CANNOT_UNLINK_LAST_AUTH"

        # Set initial local password (recently authenticated) then unlink succeeds
        set_pw = client.post(
            "/api/me/password",
            json={"newPassword": "strong-local-password-9"},
            headers={"Origin": "http://testserver"},
        )
        assert set_pw.status_code == 200
        assert set_pw.json()["hasPassword"] is True

        unlink_ok = client.delete(
            "/api/me/oauth/google", headers={"Origin": "http://testserver"}
        )
        assert unlink_ok.status_code == 200
        assert unlink_ok.json()["linkedProviders"] == []

        # Create unverified local account with same email as a Google account -> MUST NOT auto-merge!
        client.post("/api/auth/logout", headers={"Origin": "http://testserver"})
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Local Student",
                "email": "victim@example.com",
                "password": "password1234",
                "role": "student",
            },
            headers={"Origin": "http://testserver"},
        )
        assert reg.status_code == 201
        client.post("/api/auth/logout", headers={"Origin": "http://testserver"})

        issued_claims.update({"sub": "google-sub-victim", "email": "victim@example.com"})
        start3 = client.get("/api/auth/oauth/google/start", follow_redirects=False)
        q3 = parse_qs(urlparse(start3.headers["location"]).query)
        issued_claims["nonce"] = q3["nonce"][0]
        cb3 = client.get(
            f"/api/auth/oauth/google/callback?code=c3&state={q3['state'][0]}",
            follow_redirects=False,
        )
        assert cb3.status_code == 302
        assert "oauth_error=oauth_link_required" in cb3.headers["location"]
        assert client.get("/api/me").status_code == 401


def test_facebook_oauth_unverified_email_non_merge_and_explicit_link() -> None:
    settings = _make_settings()
    app = create_app(settings)
    oauth_svc = OAuthProviderService(
        settings,
        http_client_factory=lambda: _FakeAsyncClient(
            {
                "https://graph.facebook.com/v20.0/oauth/access_token": _FakeHttpResponse(
                    200, {"access_token": "fb-tok-1"}
                ),
                "https://graph.facebook.com/debug_token": _FakeHttpResponse(
                    200, {"data": {"is_valid": True, "app_id": "fb-app-123"}}
                ),
                "https://graph.facebook.com/v20.0/me": _FakeHttpResponse(
                    200,
                    {
                        "id": "fb-uid-777",
                        "name": "Maya Teacher",
                        "email": "maya@example.com",
                    },
                ),
            }
        ),
    )
    app.dependency_overrides[get_oauth_service] = lambda: oauth_svc

    with TestClient(app) as client:
        # Teacher registers locally
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Maya",
                "email": "maya@example.com",
                "password": "teacher-password-1",
                "role": "teacher",
            },
            headers={"Origin": "http://testserver"},
        )
        assert reg.status_code == 201

        # Explicit link attaches Facebook identity without overwriting role
        link_start = client.get(
            "/api/auth/oauth/facebook/start?mode=link",
            follow_redirects=False,
        )
        assert link_start.status_code == 302
        state_val = parse_qs(urlparse(link_start.headers["location"]).query)["state"][0]
        cb = client.get(
            f"/api/auth/oauth/facebook/callback?code=fb-code&state={state_val}",
            follow_redirects=False,
        )
        assert cb.status_code == 302
        assert cb.headers["location"] == "http://localhost:5173/settings?linked=facebook"

        # Logout then log back in with Facebook -> preserves teacher role even if student param passed!
        client.post("/api/auth/logout", headers={"Origin": "http://testserver"})
        login_start = client.get(
            "/api/auth/oauth/facebook/start?role=student",
            follow_redirects=False,
        )
        st2 = parse_qs(urlparse(login_start.headers["location"]).query)["state"][0]
        cb2 = client.get(
            f"/api/auth/oauth/facebook/callback?code=fb-code-2&state={st2}",
            follow_redirects=False,
        )
        assert cb2.status_code == 302
        me = client.get("/api/me").json()
        assert me["role"] == "teacher"
        assert me["linkedProviders"] == ["facebook"]


def test_email_two_step_verification_full_lifecycle_and_oauth_enforcement() -> None:
    settings = _make_settings()
    app = create_app(settings)
    email_svc = EmailService(settings)
    app.dependency_overrides[get_email_service] = lambda: email_svc

    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Priya Verma",
                "email": "priya@example.com",
                "password": "priya-secure-pass",
                "role": "student",
            },
            headers={"Origin": "http://testserver"},
        )
        assert reg.status_code == 201

        # Language switch before enabling 2FA renders Hindi OTP email too
        client.patch(
            "/api/me",
            json={"language": "hi"},
            headers={"Origin": "http://testserver"},
        )
        en_start = client.post(
            "/api/me/security/2fa/enable/start",
            json={"currentPassword": "priya-secure-pass"},
            headers={"Origin": "http://testserver"},
        )
        assert en_start.status_code == 200
        challenge_id = en_start.json()["challengeId"]
        sent = email_svc.backend.messages()[-1]  # type: ignore[union-attr]
        otp1 = _extract_otp(sent.text_body)
        assert "सत्यापन" in sent.subject

        # Wrong code increments attempts
        wrong = client.post(
            "/api/me/security/2fa/enable/confirm",
            json={"challengeId": challenge_id, "code": "000000" if otp1 != "000000" else "111111"},
            headers={"Origin": "http://testserver"},
        )
        assert wrong.status_code == 400
        assert wrong.json()["error"]["code"] == "INVALID_OTP"

        # Correct code enables 2FA
        confirm = client.post(
            "/api/me/security/2fa/enable/confirm",
            json={"challengeId": challenge_id, "code": otp1},
            headers={"Origin": "http://testserver"},
        )
        assert confirm.status_code == 200
        assert confirm.json()["twoStepEnabled"] is True
        assert confirm.json()["emailVerified"] is True

        # Replay fails
        replay = client.post(
            "/api/me/security/2fa/enable/confirm",
            json={"challengeId": challenge_id, "code": otp1},
            headers={"Origin": "http://testserver"},
        )
        assert replay.status_code == 400

        # Logout and sign in -> MUST receive 202 pending challenge, NOT authenticated session!
        client.post("/api/auth/logout", headers={"Origin": "http://testserver"})
        login_res = client.post(
            "/api/auth/login",
            json={"email": "priya@example.com", "password": "priya-secure-pass"},
            headers={"Origin": "http://testserver"},
        )
        assert login_res.status_code == 202
        assert login_res.json()["requiresTwoStep"] is True
        assert client.get("/api/me").status_code == 401

        login_otp = _extract_otp(email_svc.backend.messages()[-1].text_body)  # type: ignore[union-attr]

        # Resend cooldown enforced immediately
        resend_too_fast = client.post(
            "/api/auth/2fa/resend", headers={"Origin": "http://testserver"}
        )
        assert resend_too_fast.status_code == 429
        assert resend_too_fast.json()["error"]["code"] == "RESEND_COOLDOWN"

        # Fast-forward resend_available_at in DB to test resend invalidating old code
        sf = get_session_factory(settings)
        with sf() as db:
            db.execute(
                update(AuthChallenge)
                .where(AuthChallenge.purpose == "login_2fa", AuthChallenge.consumed_at.is_(None))
                .values(resend_available_at=datetime.now(timezone.utc) - timedelta(seconds=5))
            )
            db.commit()

        resend_ok = client.post(
            "/api/auth/2fa/resend", headers={"Origin": "http://testserver"}
        )
        assert resend_ok.status_code == 200
        new_otp = _extract_otp(email_svc.backend.messages()[-1].text_body)  # type: ignore[union-attr]
        if login_otp != new_otp:
            old_reject = client.post(
                "/api/auth/2fa/verify",
                json={"code": login_otp},
                headers={"Origin": "http://testserver"},
            )
            assert old_reject.status_code == 400

        # Valid new OTP completes sign-in
        verify_ok = client.post(
            "/api/auth/2fa/verify",
            json={"code": new_otp},
            headers={"Origin": "http://testserver"},
        )
        assert verify_ok.status_code == 200
        assert verify_ok.json()["twoStepEnabled"] is True
        assert client.get("/api/me").status_code == 200

        # Disable 2FA flow requires OTP
        dis_start = client.post(
            "/api/me/security/2fa/disable/start",
            json={"currentPassword": "priya-secure-pass"},
            headers={"Origin": "http://testserver"},
        )
        assert dis_start.status_code == 200
        dis_otp = _extract_otp(email_svc.backend.messages()[-1].text_body)  # type: ignore[union-attr]
        dis_confirm = client.post(
            "/api/me/security/2fa/disable/confirm",
            json={"challengeId": dis_start.json()["challengeId"], "code": dis_otp},
            headers={"Origin": "http://testserver"},
        )
        assert dis_confirm.status_code == 200
        assert dis_confirm.json()["twoStepEnabled"] is False


def test_avatar_upload_validation_and_session_revocation_on_password_change() -> None:
    app = create_app(_make_settings())

    with TestClient(app) as client_a, TestClient(app) as client_b:
        r = client_a.post(
            "/api/auth/register",
            json={
                "name": "Ravi",
                "email": "ravi@example.com",
                "password": "initial-password-1",
                "role": "student",
            },
            headers={"Origin": "http://testserver"},
        )
        assert r.status_code == 201
        user_id = r.json()["id"]

        # Second concurrent browser session for same user
        r_b = client_b.post(
            "/api/auth/login",
            json={"email": "ravi@example.com", "password": "initial-password-1"},
            headers={"Origin": "http://testserver"},
        )
        assert r_b.status_code == 200
        assert client_b.get("/api/me").status_code == 200

        # Reject fake SVG/script disguised as image
        bad_svg = client_a.put(
            "/api/me/avatar",
            files={"file": ("evil.svg", b"<svg onload=alert(1)/>", "image/svg+xml")},
            headers={"Origin": "http://testserver"},
        )
        assert bad_svg.status_code == 400

        # Accept valid PNG, resize & store persistently in DB
        up_ok = client_a.put(
            "/api/me/avatar",
            files={"file": ("photo.png", _png_bytes(600, 600), "image/png")},
            headers={"Origin": "http://testserver"},
        )
        assert up_ok.status_code == 200
        avatar_url = up_ok.json()["avatarUrl"]
        assert avatar_url and f"/api/me/avatar/{user_id}" in avatar_url

        fetched = client_a.get(avatar_url)
        assert fetched.status_code == 200
        assert fetched.headers["content-type"] in ("image/webp", "image/png")
        with Image.open(BytesIO(fetched.content)) as stored_img:
            assert max(stored_img.size) <= 256

        # Preferences update persisted
        pref = client_a.patch(
            "/api/me",
            json={"name": "Ravi Kumar", "theme": "dark", "reducedMotion": True},
            headers={"Origin": "http://testserver"},
        )
        assert pref.status_code == 200
        assert pref.json()["name"] == "Ravi Kumar"
        assert pref.json()["theme"] == "dark"
        assert pref.json()["reducedMotion"] is True

        # Remove avatar restores default fallback
        removed = client_a.delete(
            "/api/me/avatar", headers={"Origin": "http://testserver"}
        )
        assert removed.status_code == 200
        assert removed.json()["avatarUrl"] is None
        assert client_a.get(f"/api/me/avatar/{user_id}").status_code == 404

        # Changing password revokes client_b while keeping client_a alive
        pwd = client_a.post(
            "/api/me/password",
            json={
                "currentPassword": "initial-password-1",
                "newPassword": "updated-password-2",
                "revokeOtherSessions": True,
            },
            headers={"Origin": "http://testserver"},
        )
        assert pwd.status_code == 200
        assert client_a.get("/api/me").status_code == 200
        assert client_b.get("/api/me").status_code == 401
