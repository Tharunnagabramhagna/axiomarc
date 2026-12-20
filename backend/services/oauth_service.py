"""Official Google OIDC and Facebook OAuth 2.0 protocol helpers."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
from typing import Any, Callable, Literal
from urllib.parse import urlencode

from fastapi import status
from google.auth.transport import requests as google_auth_requests
from google.oauth2 import id_token as google_id_token
import httpx

from backend.core.config import Settings
from backend.core.errors import AppError
from backend.core.security import pkce_code_challenge

OAuthProvider = Literal["google", "facebook"]

_GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")

_FACEBOOK_AUTH_URL = "https://www.facebook.com/v20.0/dialog/oauth"
_FACEBOOK_TOKEN_URL = "https://graph.facebook.com/v20.0/oauth/access_token"
_FACEBOOK_DEBUG_URL = "https://graph.facebook.com/debug_token"
_FACEBOOK_ME_URL = "https://graph.facebook.com/v20.0/me"


@dataclass(frozen=True)
class VerifiedOAuthProfile:
    """Verified identity claims extracted server-side from an OAuth provider."""

    provider: OAuthProvider
    subject: str
    email: str | None
    email_verified: bool
    name: str


def _default_google_id_token_verifier(
    token: str, audience: str
) -> dict[str, Any]:
    req = google_auth_requests.Request()
    return dict(google_id_token.verify_oauth2_token(token, req, audience=audience))


class OAuthProviderService:
    """Server-side authorization URL builder and token/claims verifier for Google and Facebook."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client_factory: Callable[[], httpx.AsyncClient] | None = None,
        google_token_verifier: Callable[[str, str], dict[str, Any]] | None = None,
    ) -> None:
        self._settings = settings
        self._http_client_factory = http_client_factory or (
            lambda: httpx.AsyncClient(timeout=15.0)
        )
        self._google_token_verifier = (
            google_token_verifier or _default_google_id_token_verifier
        )

    def resolve_redirect_uri(self, provider: OAuthProvider) -> str:
        """Return canonical configured callback URI for the given provider."""
        if provider == "google" and self._settings.google_oauth_redirect_uri:
            return self._settings.google_oauth_redirect_uri.strip()
        if provider == "facebook" and self._settings.facebook_oauth_redirect_uri:
            return self._settings.facebook_oauth_redirect_uri.strip()
        base = self._settings.app_base_url.rstrip("/")
        return f"{base}/api/auth/oauth/{provider}/callback"

    def ensure_configured(self, provider: OAuthProvider) -> None:
        """Raise 503 if the requested OAuth provider credentials are absent."""
        if provider == "google" and not self._settings.has_google_oauth():
            raise AppError(
                code="OAUTH_NOT_CONFIGURED",
                message="Google sign-in is not configured on this server.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if provider == "facebook" and not self._settings.has_facebook_oauth():
            raise AppError(
                code="OAUTH_NOT_CONFIGURED",
                message="Facebook sign-in is not configured on this server.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

    def build_authorization_url(
        self,
        provider: OAuthProvider,
        *,
        state: str,
        code_verifier: str,
        nonce: str,
    ) -> str:
        """Build an official provider authorization URL using PKCE (S256), state, and nonce."""
        self.ensure_configured(provider)
        redirect_uri = self.resolve_redirect_uri(provider)
        challenge = pkce_code_challenge(code_verifier)
        if provider == "google":
            params = {
                "client_id": (self._settings.google_oauth_client_id or "").strip(),
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": "openid email profile",
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "prompt": "select_account",
                "access_type": "online",
            }
            return f"{_GOOGLE_AUTH_URL}?{urlencode(params)}"

        params = {
            "client_id": (self._settings.facebook_oauth_app_id or "").strip(),
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "email,public_profile",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        return f"{_FACEBOOK_AUTH_URL}?{urlencode(params)}"

    async def exchange_and_verify(
        self,
        provider: OAuthProvider,
        *,
        code: str,
        code_verifier: str,
        expected_nonce: str,
    ) -> VerifiedOAuthProfile:
        """Exchange authorization code server-side and strictly verify identity claims."""
        self.ensure_configured(provider)
        if provider == "google":
            return await self._exchange_google(
                code=code,
                code_verifier=code_verifier,
                expected_nonce=expected_nonce,
            )
        return await self._exchange_facebook(
            code=code,
            code_verifier=code_verifier,
        )

    async def _exchange_google(
        self,
        *,
        code: str,
        code_verifier: str,
        expected_nonce: str,
    ) -> VerifiedOAuthProfile:
        client_id = (self._settings.google_oauth_client_id or "").strip()
        assert self._settings.google_oauth_client_secret is not None
        client_secret = self._settings.google_oauth_client_secret.get_secret_value().strip()
        redirect_uri = self.resolve_redirect_uri("google")

        async with self._http_client_factory() as client:
            resp = await client.post(
                _GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": code_verifier,
                },
            )
        if resp.status_code != 200:
            raise AppError(
                code="OAUTH_EXCHANGE_FAILED",
                message="Google sign-in could not be completed. Please try again.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        token_payload = resp.json()
        raw_id_token = token_payload.get("id_token")
        if not isinstance(raw_id_token, str) or not raw_id_token.strip():
            raise AppError(
                code="OAUTH_INVALID_TOKEN",
                message="Google did not return a verifiable identity token.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            claims = self._google_token_verifier(raw_id_token, client_id)
        except Exception as exc:
            raise AppError(
                code="OAUTH_INVALID_TOKEN",
                message="Google identity token validation failed.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            ) from exc

        issuer = str(claims.get("iss") or "")
        if issuer not in _GOOGLE_ISSUERS:
            raise AppError(
                code="OAUTH_INVALID_TOKEN",
                message="Unexpected Google token issuer.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        aud = str(claims.get("aud") or "")
        if aud != client_id:
            raise AppError(
                code="OAUTH_INVALID_TOKEN",
                message="Unexpected Google token audience.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        token_nonce = str(claims.get("nonce") or "")
        if not expected_nonce or not hmac.compare_digest(token_nonce, expected_nonce):
            raise AppError(
                code="OAUTH_NONCE_MISMATCH",
                message="Google authentication nonce mismatch.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        subject = str(claims.get("sub") or "").strip()
        if not subject:
            raise AppError(
                code="OAUTH_INVALID_TOKEN",
                message="Google identity is missing subject identifier.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        raw_email = claims.get("email")
        email = str(raw_email).strip().lower() if isinstance(raw_email, str) and raw_email.strip() else None
        email_verified = claims.get("email_verified") is True
        name = str(claims.get("name") or "").strip()
        if not name and email:
            name = email.split("@", 1)[0]
        return VerifiedOAuthProfile(
            provider="google",
            subject=subject,
            email=email,
            email_verified=email_verified,
            name=name or "Google Learner",
        )

    async def _exchange_facebook(
        self,
        *,
        code: str,
        code_verifier: str,
    ) -> VerifiedOAuthProfile:
        app_id = (self._settings.facebook_oauth_app_id or "").strip()
        assert self._settings.facebook_oauth_app_secret is not None
        app_secret = self._settings.facebook_oauth_app_secret.get_secret_value().strip()
        redirect_uri = self.resolve_redirect_uri("facebook")

        async with self._http_client_factory() as client:
            token_resp = await client.get(
                _FACEBOOK_TOKEN_URL,
                params={
                    "client_id": app_id,
                    "client_secret": app_secret,
                    "redirect_uri": redirect_uri,
                    "code": code,
                    "code_verifier": code_verifier,
                },
            )
            if token_resp.status_code != 200:
                raise AppError(
                    code="OAUTH_EXCHANGE_FAILED",
                    message="Facebook sign-in could not be completed. Please try again.",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                )
            access_token = str(token_resp.json().get("access_token") or "").strip()
            if not access_token:
                raise AppError(
                    code="OAUTH_INVALID_TOKEN",
                    message="Facebook did not return an access token.",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                )

            # Verify token belongs to our Facebook app and is currently valid.
            debug_resp = await client.get(
                _FACEBOOK_DEBUG_URL,
                params={
                    "input_token": access_token,
                    "access_token": f"{app_id}|{app_secret}",
                },
            )
            if debug_resp.status_code != 200:
                raise AppError(
                    code="OAUTH_INVALID_TOKEN",
                    message="Facebook token inspection failed.",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                )
            debug_data = debug_resp.json().get("data") or {}
            if not debug_data.get("is_valid") or str(debug_data.get("app_id") or "") != app_id:
                raise AppError(
                    code="OAUTH_INVALID_TOKEN",
                    message="Facebook token failed application validation.",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                )

            appsecret_proof = hmac.new(
                app_secret.encode("utf-8"),
                access_token.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            me_resp = await client.get(
                _FACEBOOK_ME_URL,
                params={
                    "fields": "id,name,email",
                    "access_token": access_token,
                    "appsecret_proof": appsecret_proof,
                },
            )
        if me_resp.status_code != 200:
            raise AppError(
                code="OAUTH_INVALID_TOKEN",
                message="Could not retrieve verified Facebook profile.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        profile = me_resp.json()
        subject = str(profile.get("id") or "").strip()
        if not subject:
            raise AppError(
                code="OAUTH_INVALID_TOKEN",
                message="Facebook identity is missing user id.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        raw_email = profile.get("email")
        email = str(raw_email).strip().lower() if isinstance(raw_email, str) and raw_email.strip() else None
        # Facebook Graph API email is not asserted cryptographically verified via OIDC here,
        # so keep email_verified=False to forbid silent auto-merging with existing local accounts.
        email_verified = False
        name = str(profile.get("name") or "").strip()
        if not name and email:
            name = email.split("@", 1)[0]
        return VerifiedOAuthProfile(
            provider="facebook",
            subject=subject,
            email=email,
            email_verified=email_verified,
            name=name or "Facebook Learner",
        )
