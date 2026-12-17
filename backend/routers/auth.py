"""Authentication, HttpOnly session cookie, and user preference routes."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response, status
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
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)
from backend.dependencies import (
    UserContext,
    get_app_settings,
    get_authenticated_user,
    get_db_session,
)
from backend.schemas.auth import (
    AccountResponse,
    LoginRequest,
    RegisterRequest,
    UserPreferencesRequest,
)
from database.queries import (
    create_session,
    create_user,
    delete_session,
    get_user_by_email,
    update_user_language,
)

router = APIRouter(tags=["auth"])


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

    raw_token = generate_session_token()
    expires_at = datetime.now(timezone.utc) + timedelta(
        hours=settings.session_ttl_hours
    )
    create_session(db, user.id, hash_session_token(raw_token), expires_at)
    _set_session_cookie(response, raw_token, settings)

    return AccountResponse(
        id=str(user.id),
        role="teacher" if user.role == "teacher" else "student",
        name=user.name,
        language=user.language,  # type: ignore[arg-type]
    )


@router.post("/auth/login", response_model=AccountResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Authenticate credentials and issue an HttpOnly session cookie."""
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

    verified_user = None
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

    old_token = request.cookies.get(settings.session_cookie_name)
    if old_token:
        delete_session(db, hash_session_token(old_token))

    raw_token = generate_session_token()
    expires_at = datetime.now(timezone.utc) + timedelta(
        hours=settings.session_ttl_hours
    )
    create_session(db, user.id, hash_session_token(raw_token), expires_at)
    _set_session_cookie(response, raw_token, settings)

    return AccountResponse(
        id=str(user.id),
        role="teacher" if user.role == "teacher" else "student",
        name=user.name or user.email.split("@")[0],
        language=user.language,  # type: ignore[arg-type]
    )


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> Response:
    """Revoke the current session token and clear the session cookie."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token:
        delete_session(db, hash_session_token(raw_token))
    _clear_session_cookie(response, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=AccountResponse)
def get_me(
    user: UserContext = Depends(get_authenticated_user),
) -> AccountResponse:
    """Return the currently authenticated user profile."""
    return AccountResponse(
        id=user.user_id,
        role=user.role,
        name=user.name,
        language=user.language,
    )


@router.patch("/me", response_model=AccountResponse)
def update_me(
    payload: UserPreferencesRequest,
    user: UserContext = Depends(get_authenticated_user),
    db: Session = Depends(get_db_session),
) -> AccountResponse:
    """Update the authenticated user's preferred language."""
    try:
        user_pk = int(user.user_id)
    except ValueError as exc:
        raise AppError(
            code="INVALID_USER",
            message="Authenticated user ID is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    updated = update_user_language(db, user_pk, payload.language)
    return AccountResponse(
        id=str(updated.id),
        role="teacher" if updated.role == "teacher" else "student",
        name=updated.name or updated.email.split("@")[0],
        language=updated.language,  # type: ignore[arg-type]
    )
