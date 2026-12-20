"""Authentication, OAuth 2.0/OIDC, Email 2-Step Verification, and account settings routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Path,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core.config import Settings
from backend.core.errors import AppError
from backend.core.rate_limit import (
    client_ip_from_request,
    enforce_rate_limit,
    get_rate_limiter,
)
from backend.core.security import (
    generate_pkce_verifier,
    generate_session_token,
    has_local_password,
    hash_password,
    hash_session_token,
    verify_password,
)
from backend.dependencies import (
    UserContext,
    get_app_settings,
    get_authenticated_session,
    get_authenticated_user,
    get_db_session,
    get_email_service,
    get_oauth_service,
)
from backend.schemas.auth import (
    AccountResponse,
    AuthProvidersResponse,
    LoginRequest,
    OAuthProviderName,
    PasswordChangeRequest,
    ReauthRequest,
    RegisterRequest,
    TwoStepChallengeResponse,
    TwoStepCodeRequest,
    TwoStepResendRequest,
    TwoStepToggleConfirmRequest,
    TwoStepToggleStartRequest,
    TwoStepToggleStartResponse,
    UserPreferencesRequest,
)
from backend.services.auth_service import (
    consume_oauth_state_challenge,
    create_and_send_otp_challenge,
    create_oauth_state_challenge,
    delete_user_avatar,
    is_recently_authenticated,
    process_and_save_avatar,
    resend_otp_challenge,
    resolve_or_create_oauth_user,
    serialize_account,
    verify_and_consume_otp_challenge,
)
from backend.services.email_service import EmailService
from backend.services.oauth_service import OAuthProviderService
from database.models import AuthChallenge, Session as UserSession, User, UserAvatar, UserOAuthIdentity
from database.queries import (
    create_session,
    create_user,
    delete_session,
    get_session_with_user,
    get_user_by_email,
)

router = APIRouter(tags=["auth"])

_OAUTH_BIND_COOKIE = "axiomarc_oauth_bind"
_MAX_AVATAR_BYTES = 5 * 1024 * 1024


def _set_session_cookie(
    response: Response,
    token: str,
    settings: Settings,
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )


def _clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
    )


def _set_pending_2fa_cookie(
    response: Response,
    challenge_id: str,
    binding_token: str,
    settings: Settings,
) -> None:
    response.set_cookie(
        key=settings.pending_2fa_cookie_name,
        value=f"{challenge_id}.{binding_token}",
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
        max_age=max(60, int(settings.otp_ttl_seconds)) + 60,
        path="/",
    )


def _clear_pending_2fa_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.pending_2fa_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
    )


def _read_pending_2fa_cookie(
    request: Request, settings: Settings
) -> tuple[str, str]:
    raw = request.cookies.get(settings.pending_2fa_cookie_name) or ""
    if "." not in raw:
        raise AppError(
            code="CHALLENGE_EXPIRED",
            message="Two-step verification challenge is missing or expired. Sign in again.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    challenge_id, binding_token = raw.split(".", 1)
    if not challenge_id or not binding_token:
        raise AppError(
            code="CHALLENGE_EXPIRED",
            message="Two-step verification challenge is invalid. Sign in again.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return challenge_id, binding_token


def _safe_next_path(raw: str | None, *, default_path: str = "/student") -> str:
    cleaned = (raw or "").strip()
    if (
        not cleaned
        or not cleaned.startswith("/")
        or cleaned.startswith("//")
        or "\\" in cleaned
        or "\r" in cleaned
        or "\n" in cleaned
    ):
        return default_path
    return cleaned


def _require_recent_auth_or_password(
    *,
    user: User,
    session_row: UserSession,
    settings: Settings,
    current_password: str | None,
) -> None:
    if current_password is not None:
        if not has_local_password(user.password_hash):
            raise AppError(
                code="RECENT_AUTH_REQUIRED",
                message="Your account uses external sign-in. Confirm with a recent sign-in first.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if not verify_password(current_password, user.password_hash):
            raise AppError(
                code="INVALID_CREDENTIALS",
                message="Current password is incorrect.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        session_row.reauthenticated_at = datetime.now(timezone.utc)
        return
    if not is_recently_authenticated(session_row, settings):
        raise AppError(
            code="RECENT_AUTH_REQUIRED",
            message="For your security, please verify your password or sign in again before changing this setting.",
            status_code=status.HTTP_403_FORBIDDEN,
        )


def _issue_session_for_user(
    db: Session,
    *,
    request: Request,
    response: Response,
    settings: Settings,
    user: User,
    delete_old_session: bool = True,
) -> None:
    if delete_old_session:
        old_token = request.cookies.get(settings.session_cookie_name)
        if old_token:
            delete_session(db, hash_session_token(old_token))
    now = datetime.now(timezone.utc)
    raw_token = generate_session_token()
    expires_at = now + timedelta(hours=settings.session_ttl_hours)
    sess = create_session(db, user.id, hash_session_token(raw_token), expires_at)
    sess.reauthenticated_at = now
    db.commit()
    _set_session_cookie(response, raw_token, settings)


@router.get("/auth/providers", response_model=AuthProvidersResponse)
def get_auth_providers(
    settings: Settings = Depends(get_app_settings),
    email_service: EmailService = Depends(get_email_service),
) -> AuthProvidersResponse:
    """Expose public capability flags for OAuth providers and transactional email."""
    return AuthProvidersResponse(
        google=settings.has_google_oauth(),
        facebook=settings.has_facebook_oauth(),
        emailDelivery=email_service.is_configured(),
    )


@router.post(
    "/auth/register",
    response_model=AccountResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Create a new account and start an HttpOnly authenticated session."""
    client_ip = client_ip_from_request(request)
    enforce_rate_limit(
        settings=settings,
        key=f"register_ip:{client_ip}",
        limit=settings.rate_limit_register_per_min,
        message="Too many account registrations from this network. Please wait a minute and try again.",
    )
    if (
        payload.role == "teacher"
        and settings.teacher_invite_code is not None
        and settings.teacher_invite_code.get_secret_value().strip()
    ):
        expected_code = settings.teacher_invite_code.get_secret_value().strip()
        if (payload.inviteCode or "").strip() != expected_code:
            raise AppError(
                code="FORBIDDEN",
                message="Valid teacher verification code is required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    if get_user_by_email(db, payload.email) is not None:
        raise AppError(
            code="EMAIL_EXISTS",
            message="An account with this email already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )

    try:
        user = create_user(
            db,
            email=payload.email,
            password_hash=hash_password(payload.password),
            role=payload.role,
            name=payload.name,
            language=None,
        )
    except IntegrityError as exc:
        raise AppError(
            code="EMAIL_EXISTS",
            message="An account with this email already exists.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc

    _issue_session_for_user(
        db,
        request=request,
        response=response,
        settings=settings,
        user=user,
        delete_old_session=False,
    )
    return serialize_account(db, user)


@router.post(
    "/auth/login",
    response_model=AccountResponse | TwoStepChallengeResponse,
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
    email_service: EmailService = Depends(get_email_service),
    db: Session = Depends(get_db_session),
) -> AccountResponse | JSONResponse:
    """Authenticate credentials and issue an HttpOnly session cookie or 2FA challenge."""
    client_ip = client_ip_from_request(request)
    normalized_email = payload.email.strip().lower()
    per_pair_limit = settings.rate_limit_auth_fail_per_min
    guards: tuple[tuple[str, int], ...] = (
        (f"login_fail:{normalized_email}:{client_ip}", per_pair_limit),
        (f"login_fail_acct:{normalized_email}", max(per_pair_limit * 3, 30)),
        (f"login_fail_ip:{client_ip}", 120),
    )
    limiter = get_rate_limiter()
    reserved = False
    if settings.rate_limit_enabled and per_pair_limit > 0:
        allowed, retry_after = limiter.acquire_in_flight(guards)
        if not allowed:
            raise AppError(
                code="RATE_LIMITED",
                message="Too many failed sign-in attempts for this account. Wait a minute and try again.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(retry_after)},
            )
        reserved = True

    verified_user: User | None = None
    auth_rejected = False
    try:
        user = get_user_by_email(db, payload.email)
        if user is not None and verify_password(payload.password, user.password_hash):
            verified_user = user
        else:
            auth_rejected = True
    finally:
        if reserved:
            rel_ok, retry_after = limiter.release_in_flight(
                guards, record_failure=auth_rejected
            )
            if auth_rejected and not rel_ok:
                raise AppError(
                    code="RATE_LIMITED",
                    message="Too many failed sign-in attempts for this account. Wait a minute and try again.",
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(retry_after)},
                )

    if verified_user is None:
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Incorrect email or password.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    user = verified_user

    if user.two_step_enabled:
        old_token = request.cookies.get(settings.session_cookie_name)
        if old_token:
            delete_session(db, hash_session_token(old_token))
        challenge_id, binding_token, masked, ttl, cooldown = (
            await create_and_send_otp_challenge(
                db,
                settings=settings,
                email_service=email_service,
                user=user,
                purpose="login_2fa",
            )
        )
        challenge_body = TwoStepChallengeResponse(
            requiresTwoStep=True,
            maskedEmail=masked,
            expiresInSeconds=ttl,
            resendCooldownSeconds=cooldown,
        )
        resp = JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=challenge_body.model_dump(),
        )
        _clear_session_cookie(resp, settings)
        _set_pending_2fa_cookie(resp, challenge_id, binding_token or "", settings)
        return resp

    _issue_session_for_user(
        db,
        request=request,
        response=response,
        settings=settings,
        user=user,
        delete_old_session=False,
    )
    _clear_pending_2fa_cookie(response, settings)
    return serialize_account(db, user)


@router.post("/auth/2fa/verify", response_model=AccountResponse)
def verify_login_two_step(
    payload: TwoStepCodeRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Verify pending 2FA login code and mint authenticated HttpOnly session."""
    client_ip = client_ip_from_request(request)
    enforce_rate_limit(
        settings=settings,
        key=f"2fa_verify:{client_ip}",
        limit=max(settings.rate_limit_auth_fail_per_min * 2, 20),
        message="Too many verification attempts. Please wait a minute and try again.",
    )
    challenge_id, binding_token = _read_pending_2fa_cookie(request, settings)
    user = verify_and_consume_otp_challenge(
        db,
        settings=settings,
        challenge_id=challenge_id,
        purpose="login_2fa",
        code=payload.code,
        binding_token=binding_token,
    )
    _clear_pending_2fa_cookie(response, settings)
    _issue_session_for_user(
        db,
        request=request,
        response=response,
        settings=settings,
        user=user,
        delete_old_session=False,
    )
    return serialize_account(db, user)


@router.post("/auth/2fa/resend", response_model=TwoStepChallengeResponse)
async def resend_login_two_step(
    request: Request,
    settings: Settings = Depends(get_app_settings),
    email_service: EmailService = Depends(get_email_service),
    db: Session = Depends(get_db_session),
) -> TwoStepChallengeResponse:
    """Resend a fresh OTP for a pending 2FA login challenge after cooldown."""
    challenge_id, binding_token = _read_pending_2fa_cookie(request, settings)
    row = db.scalar(
        select(AuthChallenge).where(
            AuthChallenge.public_id == challenge_id,
            AuthChallenge.purpose == "login_2fa",
        )
    )
    if row is None or row.user_id is None:
        raise AppError(
            code="CHALLENGE_EXPIRED",
            message="Two-step challenge expired. Sign in again.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    user = db.get(User, row.user_id)
    if user is None:
        raise AppError(
            code="UNAUTHORIZED",
            message="Account not found.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    masked, ttl, cooldown = await resend_otp_challenge(
        db,
        settings=settings,
        email_service=email_service,
        user=user,
        challenge_id=challenge_id,
        purpose="login_2fa",
        binding_token=binding_token,
    )
    return TwoStepChallengeResponse(
        requiresTwoStep=True,
        maskedEmail=masked,
        expiresInSeconds=ttl,
        resendCooldownSeconds=cooldown,
    )


@router.get("/auth/oauth/{provider}/start")
def start_oauth(
    request: Request,
    provider: OAuthProviderName = Path(...),
    mode: Literal["login", "link"] = Query(default="login"),
    role: Literal["student", "teacher"] | None = Query(default=None),
    next_path: str | None = Query(default=None, alias="next"),
    settings: Settings = Depends(get_app_settings),
    oauth_service: OAuthProviderService = Depends(get_oauth_service),
    db: Session = Depends(get_db_session),
) -> RedirectResponse:
    """Initiate server-driven OAuth 2.0 / OIDC login or explicit account linking."""
    oauth_service.ensure_configured(provider)

    actor_user_id: int | None = None
    if mode == "link":
        raw_token = request.cookies.get(settings.session_cookie_name)
        resolved = (
            get_session_with_user(db, hash_session_token(raw_token))
            if raw_token
            else None
        )
        if resolved is None:
            raise AppError(
                code="UNAUTHORIZED",
                message="Sign in before linking an external account.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        sess_row, actor = resolved
        if not is_recently_authenticated(sess_row, settings):
            raise AppError(
                code="RECENT_AUTH_REQUIRED",
                message="Verify your password or sign in again before linking an external account.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        actor_user_id = actor.id

    # Enforce invite-code policy for OAuth sign-ups: teachers with invite-code gate must register via invite flow.
    effective_role: Literal["student", "teacher"] | None = role
    if (
        effective_role == "teacher"
        and settings.teacher_invite_code is not None
        and settings.teacher_invite_code.get_secret_value().strip()
    ):
        raise AppError(
            code="FORBIDDEN",
            message="Teacher sign-ups require a verification code via email registration.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    default_dest = "/settings" if mode == "link" else ("/teacher" if effective_role == "teacher" else "/student")
    safe_next = _safe_next_path(next_path, default_path=default_dest)

    code_verifier = generate_pkce_verifier()
    nonce = generate_pkce_verifier()[:32]
    state_token, binding_secret = create_oauth_state_challenge(
        db,
        settings=settings,
        provider=provider,
        flow_mode=mode,
        code_verifier=code_verifier,
        nonce=nonce,
        role_choice=effective_role,
        next_path=safe_next,
        actor_user_id=actor_user_id,
    )
    auth_url = oauth_service.build_authorization_url(
        provider,
        state=state_token,
        code_verifier=code_verifier,
        nonce=nonce,
    )
    resp = RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)
    resp.set_cookie(
        key=_OAUTH_BIND_COOKIE,
        value=binding_secret,
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
        max_age=600,
        path="/",
    )
    return resp


@router.get("/auth/oauth/{provider}/callback")
async def oauth_callback(
    request: Request,
    provider: OAuthProviderName = Path(...),
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    settings: Settings = Depends(get_app_settings),
    oauth_service: OAuthProviderService = Depends(get_oauth_service),
    email_service: EmailService = Depends(get_email_service),
    db: Session = Depends(get_db_session),
) -> RedirectResponse:
    """Handle official OAuth provider redirect, verify state/tokens, and finish login/link."""
    frontend_base = settings.frontend_base_url.rstrip("/")

    def _error_redirect(err_code: str, *, flow_mode: str = "login") -> RedirectResponse:
        target = "/settings" if flow_mode == "link" else "/sign-in"
        resp = RedirectResponse(
            url=f"{frontend_base}{target}?oauth_error={quote(err_code)}",
            status_code=status.HTTP_302_FOUND,
        )
        resp.delete_cookie(key=_OAUTH_BIND_COOKIE, path="/")
        return resp

    if error:
        return _error_redirect("cancelled")
    if not code or not state:
        return _error_redirect("missing_code")

    binding_secret = request.cookies.get(_OAUTH_BIND_COOKIE)
    flow_mode: str = "login"
    try:
        state_payload = consume_oauth_state_challenge(
            db,
            provider=provider,
            state_token=state,
            binding_secret=binding_secret,
        )
        flow_mode = str(state_payload.get("flow_mode") or "login")
        profile = await oauth_service.exchange_and_verify(
            provider,
            code=code,
            code_verifier=str(state_payload.get("code_verifier") or ""),
            expected_nonce=str(state_payload.get("nonce") or ""),
        )
        user = resolve_or_create_oauth_user(
            db,
            profile=profile,
            flow_mode="link" if flow_mode == "link" else "login",
            role_choice=(
                "teacher"
                if state_payload.get("role_choice") == "teacher"
                and not (
                    settings.teacher_invite_code
                    and settings.teacher_invite_code.get_secret_value().strip()
                )
                else "student"
            ),
            actor_user_id=state_payload.get("actor_user_id"),
        )
    except AppError as exc:
        return _error_redirect(exc.code.lower(), flow_mode=flow_mode)

    if flow_mode == "link":
        resp = RedirectResponse(
            url=f"{frontend_base}/settings?linked={quote(provider)}",
            status_code=status.HTTP_302_FOUND,
        )
        resp.delete_cookie(key=_OAUTH_BIND_COOKIE, path="/")
        return resp

    if user.two_step_enabled:
        old_token = request.cookies.get(settings.session_cookie_name)
        if old_token:
            delete_session(db, hash_session_token(old_token))
        try:
            challenge_id, pending_bind, masked, _ttl, _cool = (
                await create_and_send_otp_challenge(
                    db,
                    settings=settings,
                    email_service=email_service,
                    user=user,
                    purpose="login_2fa",
                )
            )
        except AppError as exc:
            return _error_redirect(exc.code.lower(), flow_mode="login")

        resp = RedirectResponse(
            url=f"{frontend_base}/sign-in?two_step=1&masked={quote(masked)}",
            status_code=status.HTTP_302_FOUND,
        )
        resp.delete_cookie(key=_OAUTH_BIND_COOKIE, path="/")
        _clear_session_cookie(resp, settings)
        _set_pending_2fa_cookie(resp, challenge_id, pending_bind or "", settings)
        return resp

    role_default = "/teacher" if user.role == "teacher" else "/student"
    next_dest = _safe_next_path(
        state_payload.get("next_path"), default_path=role_default
    )
    if user.role == "student" and next_dest.startswith("/teacher"):
        next_dest = "/student"
    elif user.role == "teacher" and next_dest.startswith("/student"):
        next_dest = "/teacher"

    resp = RedirectResponse(
        url=f"{frontend_base}{next_dest}",
        status_code=status.HTTP_302_FOUND,
    )
    resp.delete_cookie(key=_OAUTH_BIND_COOKIE, path="/")
    _clear_pending_2fa_cookie(resp, settings)
    _issue_session_for_user(db, request=request, response=resp, settings=settings, user=user)
    return resp


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> Response:
    """Revoke the current session token and clear session and 2FA pending cookies."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token:
        delete_session(db, hash_session_token(raw_token))
    _clear_session_cookie(response, settings)
    _clear_pending_2fa_cookie(response, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=AccountResponse)
def get_me(
    user: UserContext = Depends(get_authenticated_user),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Return the currently authenticated user profile and preferences."""
    db_user = db.get(User, int(user.user_id))
    if db_user is None:
        raise AppError(
            code="UNAUTHORIZED",
            message="Authentication required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return serialize_account(db, db_user)


@router.patch("/me", response_model=AccountResponse)
def update_me(
    payload: UserPreferencesRequest,
    user: UserContext = Depends(get_authenticated_user),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Update authenticated user's profile display name, language, theme, and motion preferences."""
    try:
        user_pk = int(user.user_id)
    except ValueError as exc:
        raise AppError(
            code="INVALID_USER",
            message="Authenticated user ID is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    db_user = db.get(User, user_pk)
    if db_user is None:
        raise AppError(
            code="UNAUTHORIZED",
            message="Authentication required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    if payload.language is not None:
        db_user.language = payload.language
    if payload.name is not None:
        db_user.name = payload.name
    if payload.theme is not None:
        db_user.theme = payload.theme
    if payload.reducedMotion is not None:
        db_user.reduced_motion = payload.reducedMotion
    db.commit()
    db.refresh(db_user)
    return serialize_account(db, db_user)


@router.post("/me/reauth", status_code=status.HTTP_204_NO_CONTENT)
def reauthenticate(
    payload: ReauthRequest,
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> Response:
    """Verify current password to refresh recent-authentication timestamp."""
    sess_row, db_user = session_and_user
    if not has_local_password(db_user.password_hash) or not verify_password(
        payload.currentPassword, db_user.password_hash
    ):
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Incorrect current password.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    sess_row.reauthenticated_at = datetime.now(timezone.utc)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/me/password", response_model=AccountResponse)
def update_password(
    payload: PasswordChangeRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Change local password (or set one for a recently-signed-in OAuth account)."""
    sess_row, db_user = session_and_user
    client_ip = client_ip_from_request(request)
    enforce_rate_limit(
        settings=settings,
        key=f"pwd_change:{db_user.id}:{client_ip}",
        limit=10,
        message="Too many password update attempts. Please wait a minute and try again.",
    )
    if has_local_password(db_user.password_hash):
        if not payload.currentPassword:
            raise AppError(
                code="CURRENT_PASSWORD_REQUIRED",
                message="Enter your current password to set a new one.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if not verify_password(payload.currentPassword, db_user.password_hash):
            raise AppError(
                code="INVALID_CREDENTIALS",
                message="Current password is incorrect.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        if payload.currentPassword == payload.newPassword:
            raise AppError(
                code="SAME_PASSWORD",
                message="Choose a new password that differs from your current password.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
    elif not is_recently_authenticated(sess_row, settings):
        raise AppError(
            code="RECENT_AUTH_REQUIRED",
            message="Sign in again via Google or Facebook before adding a local password.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    now = datetime.now(timezone.utc)
    db_user.password_hash = hash_password(payload.newPassword)
    sess_row.reauthenticated_at = now
    if payload.revokeOtherSessions:
        db.execute(
            delete(UserSession).where(
                UserSession.user_id == db_user.id,
                UserSession.id != sess_row.id,
            )
        )
    db.commit()
    db.refresh(db_user)
    return serialize_account(db, db_user)


async def _handle_avatar_upload(
    file: UploadFile, db_user: User, db: Session
) -> AccountResponse:
    total = 0
    chunks: list[bytes] = []
    try:
        while True:
            chunk = await file.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > _MAX_AVATAR_BYTES:
                raise AppError(
                    code="FILE_TOO_LARGE",
                    message="Avatar image must be 5 MB or smaller.",
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                )
            chunks.append(chunk)
    finally:
        await file.close()
    raw_bytes = b"".join(chunks)
    updated_user, _url = process_and_save_avatar(db, user=db_user, raw_bytes=raw_bytes)
    return serialize_account(db, updated_user)


@router.put("/me/avatar", response_model=AccountResponse)
async def upload_avatar_put(
    file: UploadFile = File(...),
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Validate, sanitize, resize, and store a profile avatar image."""
    _sess, db_user = session_and_user
    return await _handle_avatar_upload(file, db_user, db)


@router.post("/me/avatar", response_model=AccountResponse)
async def upload_avatar_post(
    file: UploadFile = File(...),
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Validate, sanitize, resize, and store a profile avatar image."""
    _sess, db_user = session_and_user
    return await _handle_avatar_upload(file, db_user, db)


@router.delete("/me/avatar", response_model=AccountResponse)
def remove_avatar(
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Remove the user's custom avatar so initials fallback renders."""
    _sess, db_user = session_and_user
    updated_user = delete_user_avatar(db, user=db_user)
    return serialize_account(db, updated_user)


@router.get("/me/avatar/{target_user_id}")
def fetch_avatar(
    target_user_id: int = Path(..., ge=1),
    _actor: UserContext = Depends(get_authenticated_user),
    db: Session = Depends(get_db_session),
) -> Response:
    """Serve stored sanitized avatar bytes from database persistence."""
    avatar = db.scalar(
        select(UserAvatar).where(UserAvatar.user_id == target_user_id)
    )
    if avatar is None:
        raise AppError(
            code="AVATAR_NOT_FOUND",
            message="No custom avatar configured.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return Response(
        content=avatar.image_data,
        media_type=avatar.content_type,
        headers={
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/me/security/2fa/enable/start",
    response_model=TwoStepToggleStartResponse,
)
async def start_enable_two_step(
    payload: TwoStepToggleStartRequest,
    settings: Settings = Depends(get_app_settings),
    email_service: EmailService = Depends(get_email_service),
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> TwoStepToggleStartResponse:
    """Send an email verification OTP before enabling 2-Step Verification."""
    sess_row, db_user = session_and_user
    _require_recent_auth_or_password(
        user=db_user,
        session_row=sess_row,
        settings=settings,
        current_password=payload.currentPassword,
    )
    challenge_id, _bind, masked, ttl, cooldown = await create_and_send_otp_challenge(
        db,
        settings=settings,
        email_service=email_service,
        user=db_user,
        purpose="enable_2fa",
    )
    return TwoStepToggleStartResponse(
        challengeId=challenge_id,
        maskedEmail=masked,
        expiresInSeconds=ttl,
        resendCooldownSeconds=cooldown,
    )


@router.post("/me/security/2fa/enable/confirm", response_model=AccountResponse)
def confirm_enable_two_step(
    payload: TwoStepToggleConfirmRequest,
    settings: Settings = Depends(get_app_settings),
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Verify emailed OTP and enable 2-Step Verification on the account."""
    _sess, db_user = session_and_user
    verified = verify_and_consume_otp_challenge(
        db,
        settings=settings,
        challenge_id=payload.challengeId,
        purpose="enable_2fa",
        code=payload.code,
        user_id=db_user.id,
    )
    verified.two_step_enabled = True
    verified.email_verified = True
    db.commit()
    db.refresh(verified)
    return serialize_account(db, verified)


@router.post(
    "/me/security/2fa/disable/start",
    response_model=TwoStepToggleStartResponse,
)
async def start_disable_two_step(
    payload: TwoStepToggleStartRequest,
    settings: Settings = Depends(get_app_settings),
    email_service: EmailService = Depends(get_email_service),
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> TwoStepToggleStartResponse:
    """Send an email verification OTP before disabling 2-Step Verification."""
    sess_row, db_user = session_and_user
    if not db_user.two_step_enabled:
        raise AppError(
            code="TWO_STEP_NOT_ENABLED",
            message="Email 2-step verification is not currently enabled.",
            status_code=status.HTTP_409_CONFLICT,
        )
    _require_recent_auth_or_password(
        user=db_user,
        session_row=sess_row,
        settings=settings,
        current_password=payload.currentPassword,
    )
    challenge_id, _bind, masked, ttl, cooldown = await create_and_send_otp_challenge(
        db,
        settings=settings,
        email_service=email_service,
        user=db_user,
        purpose="disable_2fa",
    )
    return TwoStepToggleStartResponse(
        challengeId=challenge_id,
        maskedEmail=masked,
        expiresInSeconds=ttl,
        resendCooldownSeconds=cooldown,
    )


@router.post("/me/security/2fa/disable/confirm", response_model=AccountResponse)
def confirm_disable_two_step(
    payload: TwoStepToggleConfirmRequest,
    settings: Settings = Depends(get_app_settings),
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Verify emailed OTP and disable 2-Step Verification on the account."""
    _sess, db_user = session_and_user
    verified = verify_and_consume_otp_challenge(
        db,
        settings=settings,
        challenge_id=payload.challengeId,
        purpose="disable_2fa",
        code=payload.code,
        user_id=db_user.id,
    )
    verified.two_step_enabled = False
    db.commit()
    db.refresh(verified)
    return serialize_account(db, verified)


@router.post(
    "/me/security/2fa/resend",
    response_model=TwoStepToggleStartResponse,
)
async def resend_settings_two_step(
    payload: TwoStepResendRequest,
    settings: Settings = Depends(get_app_settings),
    email_service: EmailService = Depends(get_email_service),
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> TwoStepToggleStartResponse:
    """Resend code for an active enable_2fa or disable_2fa challenge respecting cooldown."""
    _sess, db_user = session_and_user
    row = db.scalar(
        select(AuthChallenge).where(
            AuthChallenge.public_id == payload.challengeId,
            AuthChallenge.user_id == db_user.id,
            AuthChallenge.purpose.in_(("enable_2fa", "disable_2fa")),
        )
    )
    if row is None:
        raise AppError(
            code="CHALLENGE_EXPIRED",
            message="Verification challenge not found or expired.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    purpose: Literal["enable_2fa", "disable_2fa"] = (
        "enable_2fa" if row.purpose == "enable_2fa" else "disable_2fa"
    )
    masked, ttl, cooldown = await resend_otp_challenge(
        db,
        settings=settings,
        email_service=email_service,
        user=db_user,
        challenge_id=row.public_id,
        purpose=purpose,
    )
    return TwoStepToggleStartResponse(
        challengeId=row.public_id,
        maskedEmail=masked,
        expiresInSeconds=ttl,
        resendCooldownSeconds=cooldown,
    )


@router.delete("/me/oauth/{provider}", response_model=AccountResponse)
def unlink_oauth_provider(
    provider: OAuthProviderName = Path(...),
    settings: Settings = Depends(get_app_settings),
    session_and_user: tuple[UserSession, User] = Depends(get_authenticated_session),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Explicitly unlink an external sign-in provider while preventing account lockout."""
    sess_row, db_user = session_and_user
    _require_recent_auth_or_password(
        user=db_user,
        session_row=sess_row,
        settings=settings,
        current_password=None,
    )
    links = list(
        db.scalars(
            select(UserOAuthIdentity).where(UserOAuthIdentity.user_id == db_user.id)
        ).all()
    )
    target = next((item for item in links if item.provider == provider), None)
    if target is None:
        raise AppError(
            code="OAUTH_NOT_LINKED",
            message=f"{provider.title()} is not linked to this account.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if not has_local_password(db_user.password_hash) and len(links) <= 1:
        raise AppError(
            code="CANNOT_UNLINK_LAST_AUTH",
            message="Set a local password or link another provider before unlinking your only sign-in method.",
            status_code=status.HTTP_409_CONFLICT,
        )
    db.delete(target)
    db.commit()
    db.refresh(db_user)
    return serialize_account(db, db_user)
