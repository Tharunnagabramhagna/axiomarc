"""Account serialization, avatar sanitization, OAuth state/identity linking, and 2FA OTP service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from io import BytesIO
import json
import secrets
from typing import Any, Literal
from uuid import uuid4

from fastapi import status
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core.config import Settings
from backend.core.errors import AppError
from backend.core.security import (
    OAUTH_ONLY_PASSWORD_SENTINEL,
    generate_otp_code,
    has_local_password,
    hash_otp_code,
    hash_session_token,
    mask_email,
    resolve_challenge_secret,
    verify_otp_code,
)
from backend.schemas.auth import AccountResponse, OAuthProviderName, ThemePreference
from backend.services.email_service import EmailService
from backend.services.oauth_service import VerifiedOAuthProfile
from database.models import AuthChallenge, Session as UserSession, User, UserAvatar, UserOAuthIdentity

_MAX_AVATAR_UPLOAD_BYTES = 5 * 1024 * 1024
_AVATAR_DIMENSION = (256, 256)
_MIN_PIXEL_COUNT = 25_000_000


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _challenge_secret(settings: Settings) -> str:
    raw = (
        settings.auth_challenge_secret.get_secret_value()
        if settings.auth_challenge_secret
        else None
    )
    return resolve_challenge_secret(raw)


def serialize_account(db: Session, user: User) -> AccountResponse:
    """Build complete AccountResponse including linked OAuth providers and avatar URL."""
    providers_raw = list(
        db.scalars(
            select(UserOAuthIdentity.provider)
            .where(UserOAuthIdentity.user_id == user.id)
            .order_by(UserOAuthIdentity.provider.asc())
        ).all()
    )
    linked: list[OAuthProviderName] = [
        p for p in providers_raw if p in ("google", "facebook")  # type: ignore[misc]
    ]
    avatar_url: str | None = None
    if user.avatar_updated_at is not None:
        ts = int(_as_utc(user.avatar_updated_at).timestamp())  # type: ignore[union-attr]
        avatar_url = f"/api/me/avatar/{user.id}?v={ts}"

    theme_val: ThemePreference = (
        user.theme
        if user.theme in ("system", "light", "dark")  # type: ignore[operator]
        else "system"
    )
    return AccountResponse(
        id=str(user.id),
        role="teacher" if user.role == "teacher" else "student",
        name=user.name or user.email.split("@", 1)[0],
        language=user.language,  # type: ignore[arg-type]
        email=user.email,
        emailVerified=bool(user.email_verified),
        twoStepEnabled=bool(user.two_step_enabled),
        hasPassword=has_local_password(user.password_hash),
        theme=theme_val,
        reducedMotion=bool(user.reduced_motion),
        avatarUrl=avatar_url,
        linkedProviders=linked,
    )


def process_and_save_avatar(
    db: Session, *, user: User, raw_bytes: bytes
) -> tuple[User, str]:
    """Strictly validate, strip EXIF, resize to 256x256, and store avatar in DB."""
    if not raw_bytes or len(raw_bytes) > _MAX_AVATAR_UPLOAD_BYTES:
        raise AppError(
            code="INVALID_AVATAR",
            message="Avatar image must be non-empty and under 5 MB.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    prev_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = _MIN_PIXEL_COUNT
    try:
        with Image.open(BytesIO(raw_bytes)) as opened:
            if opened.format not in ("JPEG", "PNG", "WEBP"):
                raise AppError(
                    code="UNSUPPORTED_MEDIA_TYPE",
                    message="Upload a PNG, JPEG, or WebP avatar image.",
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                )
            transposed = ImageOps.exif_transpose(opened)
            if transposed.mode not in ("RGB", "RGBA"):
                transposed = transposed.convert("RGBA")
            transposed.thumbnail(_AVATAR_DIMENSION, Image.Resampling.LANCZOS)
            out_buf = BytesIO()
            try:
                transposed.save(out_buf, format="WEBP", quality=85, method=4)
                content_type = "image/webp"
            except Exception:
                out_buf = BytesIO()
                transposed.save(out_buf, format="PNG", optimize=True)
                content_type = "image/png"
            clean_bytes = out_buf.getvalue()
    except AppError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise AppError(
            code="INVALID_AVATAR",
            message="The uploaded file could not be processed as a safe avatar image.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc
    finally:
        Image.MAX_IMAGE_PIXELS = prev_max

    digest = hashlib.sha256(clean_bytes).hexdigest()
    now = _utcnow()
    existing = db.scalar(select(UserAvatar).where(UserAvatar.user_id == user.id))
    if existing is None:
        db.add(
            UserAvatar(
                user_id=user.id,
                content_type=content_type,
                image_data=clean_bytes,
                sha256=digest,
                updated_at=now,
            )
        )
    else:
        existing.content_type = content_type
        existing.image_data = clean_bytes
        existing.sha256 = digest
        existing.updated_at = now
    user.avatar_updated_at = now
    db.commit()
    db.refresh(user)
    ts = int(now.timestamp())
    return user, f"/api/me/avatar/{user.id}?v={ts}"


def delete_user_avatar(db: Session, *, user: User) -> User:
    """Remove custom avatar so user falls back to initials avatar."""
    db.execute(delete(UserAvatar).where(UserAvatar.user_id == user.id))
    user.avatar_updated_at = None
    db.commit()
    db.refresh(user)
    return user


def is_recently_authenticated(
    session_row: UserSession, settings: Settings
) -> bool:
    """Return True if session was created or re-authenticated within policy window."""
    ref_time = _as_utc(session_row.reauthenticated_at) or _as_utc(session_row.created_at)
    if ref_time is None:
        return False
    return (_utcnow() - ref_time).total_seconds() <= settings.recent_auth_window_seconds


def create_oauth_state_challenge(
    db: Session,
    *,
    settings: Settings,
    provider: OAuthProviderName,
    flow_mode: Literal["login", "link"],
    code_verifier: str,
    nonce: str,
    role_choice: Literal["student", "teacher"] | None,
    next_path: str,
    actor_user_id: int | None,
) -> tuple[str, str]:
    """Persist short-lived OAuth state & return (state_token, raw_binding_secret)."""
    public_id = f"oas_{uuid4().hex}"
    binding_secret = secrets.token_urlsafe(24)
    state_token = f"{public_id}.{secrets.token_urlsafe(16)}"
    secret_digest = hash_session_token(f"{state_token}:{binding_secret}")
    payload = {
        "provider": provider,
        "flow_mode": flow_mode,
        "code_verifier": code_verifier,
        "nonce": nonce,
        "role_choice": role_choice,
        "next_path": next_path,
        "actor_user_id": actor_user_id,
    }
    now = _utcnow()
    db.add(
        AuthChallenge(
            public_id=public_id,
            purpose="oauth_state",
            user_id=actor_user_id,
            secret_hash=secret_digest,
            payload_json=json.dumps(payload),
            attempt_count=0,
            max_attempts=1,
            expires_at=now + timedelta(minutes=10),
            created_at=now,
        )
    )
    db.commit()
    return state_token, binding_secret


def consume_oauth_state_challenge(
    db: Session,
    *,
    provider: OAuthProviderName,
    state_token: str,
    binding_secret: str | None,
) -> dict[str, Any]:
    """Atomically verify, bind, and consume an OAuth state challenge (single use)."""
    if "." not in state_token or not binding_secret:
        raise AppError(
            code="OAUTH_STATE_INVALID",
            message="OAuth authentication state could not be verified.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    public_id = state_token.split(".", 1)[0]
    row = db.scalar(
        select(AuthChallenge).where(
            AuthChallenge.public_id == public_id,
            AuthChallenge.purpose == "oauth_state",
        )
    )
    if row is None:
        raise AppError(
            code="OAUTH_STATE_INVALID",
            message="OAuth authentication state was not found or already used.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    expected_digest = hash_session_token(f"{state_token}:{binding_secret}")
    if not hmac.compare_digest(expected_digest, row.secret_hash):
        raise AppError(
            code="OAUTH_STATE_INVALID",
            message="OAuth state binding validation failed.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    now = _utcnow()
    exp = _as_utc(row.expires_at)
    if row.consumed_at is not None or (exp is not None and exp <= now):
        raise AppError(
            code="OAUTH_STATE_EXPIRED",
            message="Sign-in session expired. Please try continuing again.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    claimed = db.execute(
        update(AuthChallenge)
        .where(AuthChallenge.id == row.id, AuthChallenge.consumed_at.is_(None))
        .values(consumed_at=now, attempt_count=row.attempt_count + 1)
    )
    db.commit()
    if getattr(claimed, "rowcount", 0) != 1:
        raise AppError(
            code="OAUTH_STATE_EXPIRED",
            message="OAuth state has already been consumed.",
            status_code=status.HTTP_409_CONFLICT,
        )
    payload = json.loads(row.payload_json or "{}")
    if payload.get("provider") != provider:
        raise AppError(
            code="OAUTH_STATE_INVALID",
            message="OAuth provider mismatch.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return payload


def resolve_or_create_oauth_user(
    db: Session,
    *,
    profile: VerifiedOAuthProfile,
    flow_mode: Literal["login", "link"],
    role_choice: Literal["student", "teacher"] | None,
    actor_user_id: int | None,
) -> User:
    """Resolve authenticated user via immutable subject ID with strict anti-takeover rules."""
    existing_link = db.scalar(
        select(UserOAuthIdentity).where(
            UserOAuthIdentity.provider == profile.provider,
            UserOAuthIdentity.provider_subject == profile.subject,
        )
    )
    now = _utcnow()

    if flow_mode == "link":
        if actor_user_id is None:
            raise AppError(
                code="UNAUTHORIZED",
                message="Sign in before linking an external account.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        actor = db.get(User, actor_user_id)
        if actor is None:
            raise AppError(
                code="UNAUTHORIZED",
                message="Authenticated account not found.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        if existing_link is not None:
            if existing_link.user_id != actor.id:
                raise AppError(
                    code="OAUTH_ALREADY_LINKED",
                    message="This external account is already linked to another AxiomArc user.",
                    status_code=status.HTTP_409_CONFLICT,
                )
            existing_link.provider_email = profile.email
            existing_link.email_verified = profile.email_verified
            existing_link.updated_at = now
            db.commit()
            db.refresh(actor)
            return actor

        same_provider = db.scalar(
            select(UserOAuthIdentity).where(
                UserOAuthIdentity.user_id == actor.id,
                UserOAuthIdentity.provider == profile.provider,
            )
        )
        if same_provider is not None:
            raise AppError(
                code="OAUTH_PROVIDER_ALREADY_BOUND",
                message=f"A {profile.provider.title()} account is already linked here. Unlink it first to switch.",
                status_code=status.HTTP_409_CONFLICT,
            )

        db.add(
            UserOAuthIdentity(
                user_id=actor.id,
                provider=profile.provider,
                provider_subject=profile.subject,
                provider_email=profile.email,
                email_verified=profile.email_verified,
                created_at=now,
                updated_at=now,
            )
        )
        db.commit()
        db.refresh(actor)
        return actor

    # flow_mode == "login"
    if existing_link is not None:
        user = db.get(User, existing_link.user_id)
        if user is None:
            raise AppError(
                code="UNAUTHORIZED",
                message="Linked account was removed.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        existing_link.provider_email = profile.email or existing_link.provider_email
        existing_link.email_verified = bool(
            existing_link.email_verified or profile.email_verified
        )
        existing_link.updated_at = now
        if profile.email_verified and profile.email == user.email and not user.email_verified:
            user.email_verified = True
        db.commit()
        db.refresh(user)
        return user

    if profile.email:
        email_owner = db.scalar(
            select(User).where(User.email == profile.email)
        )
        if email_owner is not None:
            if not profile.email_verified or not email_owner.email_verified:
                raise AppError(
                    code="OAUTH_LINK_REQUIRED",
                    message=(
                        "An account with this email already exists. Sign in with your password "
                        "and link your external account in Settings."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            db.add(
                UserOAuthIdentity(
                    user_id=email_owner.id,
                    provider=profile.provider,
                    provider_subject=profile.subject,
                    provider_email=profile.email,
                    email_verified=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            db.commit()
            db.refresh(email_owner)
            return email_owner

    # Brand new user creation via OAuth
    target_role: Literal["student", "teacher"] = (
        "teacher" if role_choice == "teacher" else "student"
    )
    fallback_email = profile.email or f"{profile.provider}_{profile.subject}@oauth.axiomarc.invalid"
    new_user = User(
        email=fallback_email,
        password_hash=OAUTH_ONLY_PASSWORD_SENTINEL,
        role=target_role,
        name=profile.name[:150],
        language=None,
        email_verified=profile.email_verified,
        two_step_enabled=False,
        theme="system",
        reduced_motion=False,
    )
    try:
        db.add(new_user)
        db.flush()
        db.add(
            UserOAuthIdentity(
                user_id=new_user.id,
                provider=profile.provider,
                provider_subject=profile.subject,
                provider_email=profile.email,
                email_verified=profile.email_verified,
                created_at=now,
                updated_at=now,
            )
        )
        db.commit()
        db.refresh(new_user)
        return new_user
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="OAUTH_CONFLICT",
            message="Could not complete external sign-in due to a concurrent account update.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc


async def create_and_send_otp_challenge(
    db: Session,
    *,
    settings: Settings,
    email_service: EmailService,
    user: User,
    purpose: Literal["login_2fa", "enable_2fa", "disable_2fa"],
) -> tuple[str, str | None, str, int, int]:
    """Invalidate older active challenges of the same purpose, persist new OTP, and email it.

    Returns (challenge_id, raw_binding_secret, masked_email, expires_in, resend_cooldown).
    """
    if not email_service.is_configured():
        raise AppError(
            code="EMAIL_DELIVERY_UNAVAILABLE",
            message="Transactional email delivery is not configured on this server.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if "@" not in user.email or user.email.endswith("@oauth.axiomarc.invalid"):
        raise AppError(
            code="EMAIL_REQUIRED",
            message="A valid account email address is required for email 2-step verification.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    now = _utcnow()
    # Invalidate prior unconsumed challenges for same user & purpose.
    db.execute(
        update(AuthChallenge)
        .where(
            AuthChallenge.user_id == user.id,
            AuthChallenge.purpose == purpose,
            AuthChallenge.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )

    public_id = f"otp_{uuid4().hex}"
    code = generate_otp_code()
    secret = _challenge_secret(settings)
    secret_hash = hash_otp_code(public_id, code, secret)
    binding_token = secrets.token_urlsafe(24) if purpose == "login_2fa" else None
    masked = mask_email(user.email)
    payload: dict[str, Any] = {
        "masked_email": masked,
        "bind_hash": hash_session_token(binding_token) if binding_token else None,
    }
    ttl = max(60, int(settings.otp_ttl_seconds))
    cooldown = max(10, int(settings.otp_resend_cooldown_seconds))
    max_attempts = max(1, int(settings.otp_max_attempts))

    row = AuthChallenge(
        public_id=public_id,
        purpose=purpose,
        user_id=user.id,
        secret_hash=secret_hash,
        payload_json=json.dumps(payload),
        attempt_count=0,
        max_attempts=max_attempts,
        resend_available_at=now + timedelta(seconds=cooldown),
        expires_at=now + timedelta(seconds=ttl),
        created_at=now,
    )
    db.add(row)
    db.commit()

    email_purpose: Literal["login", "enable", "disable"] = (
        "login"
        if purpose == "login_2fa"
        else ("enable" if purpose == "enable_2fa" else "disable")
    )
    try:
        await email_service.send_2fa_code(
            to_email=user.email,
            recipient_name=user.name or user.email.split("@", 1)[0],
            code=code,
            purpose=email_purpose,
            expires_minutes=max(1, ttl // 60),
            language=user.language or "en",
        )
    except Exception:
        # Clean up unsent challenge so invalid delivery never leaves stale open challenge.
        db.execute(
            update(AuthChallenge)
            .where(AuthChallenge.public_id == public_id)
            .values(consumed_at=_utcnow())
        )
        db.commit()
        raise

    return public_id, binding_token, masked, ttl, cooldown


async def resend_otp_challenge(
    db: Session,
    *,
    settings: Settings,
    email_service: EmailService,
    user: User,
    challenge_id: str,
    purpose: Literal["login_2fa", "enable_2fa", "disable_2fa"],
    binding_token: str | None = None,
) -> tuple[str, int, int]:
    """Enforce resend cooldown, rotate OTP code (invalidating previous), and resend email."""
    row = db.scalar(
        select(AuthChallenge).where(
            AuthChallenge.public_id == challenge_id,
            AuthChallenge.purpose == purpose,
            AuthChallenge.user_id == user.id,
        )
    )
    if row is None or row.consumed_at is not None:
        raise AppError(
            code="CHALLENGE_EXPIRED",
            message="Verification challenge has expired or been used. Start again.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if purpose == "login_2fa":
        payload = json.loads(row.payload_json or "{}")
        expected_bind = payload.get("bind_hash")
        if not binding_token or not expected_bind or not hmac.compare_digest(
            hash_session_token(binding_token), str(expected_bind)
        ):
            raise AppError(
                code="CHALLENGE_INVALID",
                message="Verification session mismatch.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

    now = _utcnow()
    resend_at = _as_utc(row.resend_available_at)
    if resend_at is not None and resend_at > now:
        retry_after = max(1, int((resend_at - now).total_seconds()) + 1)
        raise AppError(
            code="RESEND_COOLDOWN",
            message="Please wait before requesting another verification code.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(retry_after)},
        )

    code = generate_otp_code()
    secret = _challenge_secret(settings)
    ttl = max(60, int(settings.otp_ttl_seconds))
    cooldown = max(10, int(settings.otp_resend_cooldown_seconds))

    row.secret_hash = hash_otp_code(row.public_id, code, secret)
    row.attempt_count = 0
    row.expires_at = now + timedelta(seconds=ttl)
    row.resend_available_at = now + timedelta(seconds=cooldown)
    db.commit()

    email_purpose: Literal["login", "enable", "disable"] = (
        "login"
        if purpose == "login_2fa"
        else ("enable" if purpose == "enable_2fa" else "disable")
    )
    await email_service.send_2fa_code(
        to_email=user.email,
        recipient_name=user.name or user.email.split("@", 1)[0],
        code=code,
        purpose=email_purpose,
        expires_minutes=max(1, ttl // 60),
        language=user.language or "en",
    )
    payload = json.loads(row.payload_json or "{}")
    return str(payload.get("masked_email") or mask_email(user.email)), ttl, cooldown


def verify_and_consume_otp_challenge(
    db: Session,
    *,
    settings: Settings,
    challenge_id: str,
    purpose: Literal["login_2fa", "enable_2fa", "disable_2fa"],
    code: str,
    user_id: int | None = None,
    binding_token: str | None = None,
) -> User:
    """Verify 6-digit OTP atomically with constant-time HMAC comparison and attempt limit."""
    filters = [
        AuthChallenge.public_id == challenge_id,
        AuthChallenge.purpose == purpose,
    ]
    if user_id is not None:
        filters.append(AuthChallenge.user_id == user_id)

    row = db.scalar(select(AuthChallenge).where(*filters))
    if row is None or row.consumed_at is not None or row.user_id is None:
        raise AppError(
            code="CHALLENGE_EXPIRED",
            message="Verification code expired or already used. Request a new code.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if purpose == "login_2fa":
        payload = json.loads(row.payload_json or "{}")
        expected_bind = payload.get("bind_hash")
        if not binding_token or not expected_bind or not hmac.compare_digest(
            hash_session_token(binding_token), str(expected_bind)
        ):
            raise AppError(
                code="CHALLENGE_INVALID",
                message="Verification session mismatch.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

    now = _utcnow()
    exp = _as_utc(row.expires_at)
    if exp is not None and exp <= now:
        row.consumed_at = now
        db.commit()
        raise AppError(
            code="CHALLENGE_EXPIRED",
            message="This verification code has expired. Request a new code.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if row.attempt_count >= row.max_attempts:
        row.consumed_at = now
        db.commit()
        raise AppError(
            code="OTP_MAX_ATTEMPTS",
            message="Too many incorrect codes entered. Start a new verification challenge.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    secret = _challenge_secret(settings)
    if not verify_otp_code(row.public_id, code, row.secret_hash, secret):
        next_attempts = row.attempt_count + 1
        values: dict[str, Any] = {"attempt_count": next_attempts}
        if next_attempts >= row.max_attempts:
            values["consumed_at"] = now
        db.execute(
            update(AuthChallenge)
            .where(AuthChallenge.id == row.id)
            .values(**values)
        )
        db.commit()
        if next_attempts >= row.max_attempts:
            raise AppError(
                code="OTP_MAX_ATTEMPTS",
                message="Too many incorrect codes entered. Start a new verification challenge.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        raise AppError(
            code="INVALID_OTP",
            message="Incorrect verification code. Please check your email and try again.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    # Atomic single-use consumption prevents concurrent replay.
    claimed = db.execute(
        update(AuthChallenge)
        .where(
            AuthChallenge.id == row.id,
            AuthChallenge.consumed_at.is_(None),
            AuthChallenge.attempt_count < AuthChallenge.max_attempts,
        )
        .values(consumed_at=now)
    )
    if getattr(claimed, "rowcount", 0) != 1:
        db.rollback()
        raise AppError(
            code="CHALLENGE_EXPIRED",
            message="Verification code has already been used.",
            status_code=status.HTTP_409_CONFLICT,
        )
    db.commit()

    user = db.get(User, row.user_id)
    if user is None:
        raise AppError(
            code="UNAUTHORIZED",
            message="User account not found.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return user
