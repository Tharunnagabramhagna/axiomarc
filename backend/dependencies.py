"""FastAPI dependency providers for settings, database sessions, user context, and services."""

from dataclasses import dataclass
from functools import lru_cache
from typing import Iterator, Literal

from fastapi import Depends, Header, Request, status
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from backend.core.config import Settings, get_settings
from backend.core.errors import AppError
from backend.core.security import hash_session_token
from backend.services.attempt_repository import AttemptRepository, InsightsRepository
from backend.services.attempt_service import AttemptService
from backend.services.database_repository import DatabaseAttemptRepository
from backend.services.email_service import EmailService
from backend.services.in_memory_repository import InMemoryAttemptRepository
from backend.services.insights_service import InsightsService
from backend.services.oauth_service import OAuthProviderService
from backend.services.tutor_service import TutorService
from database.connection import DATABASE_URL as DEFAULT_DATABASE_URL
from database.models import Base, Session as UserSession, User
from database.queries import get_session_with_user


@dataclass(frozen=True)
class UserContext:
    """Authenticated actor resolved from server-side HttpOnly session."""

    user_id: str
    role: Literal["student", "teacher"] = "student"
    name: str = ""
    language: Literal["en", "hi"] | None = None


def get_app_settings(request: Request) -> Settings:
    """Provide application settings attached to the app or cached global settings."""
    app_settings = getattr(request.app.state, "settings", None)
    return app_settings if isinstance(app_settings, Settings) else get_settings()


@lru_cache(maxsize=4)
def _build_session_factory(
    database_url: str,
    pool_size: int = 10,
    max_overflow: int = 10,
    pool_timeout: int = 30,
    pool_recycle: int = 300,
) -> sessionmaker[Session]:
    kwargs: dict[str, object] = {}
    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15.0}
        if database_url == "sqlite:///:memory:":
            kwargs["poolclass"] = StaticPool
        else:
            kwargs["poolclass"] = NullPool
    else:
        kwargs["pool_size"] = pool_size
        kwargs["max_overflow"] = max_overflow
        kwargs["pool_timeout"] = pool_timeout
        kwargs["pool_pre_ping"] = True
        kwargs["pool_recycle"] = pool_recycle

    engine = create_engine(database_url, **kwargs)
    if database_url.startswith("sqlite"):
        is_memory = database_url == "sqlite:///:memory:"

        @event.listens_for(engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.close()

        if not is_memory:
            with engine.connect() as conn:
                conn.exec_driver_sql("PRAGMA journal_mode=WAL")

    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_session_factory(
    settings: Settings = Depends(get_app_settings),
) -> sessionmaker[Session]:
    """Provide SQLAlchemy sessionmaker for the configured database URL."""
    url = settings.resolved_database_url(DEFAULT_DATABASE_URL)
    return _build_session_factory(
        url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
        pool_recycle=settings.db_pool_recycle,
    )


def get_db_session(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> Iterator[Session]:
    """Yield a scoped SQLAlchemy database session per request."""
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def get_attempt_repository(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> AttemptRepository:
    """Provide the SQLAlchemy-backed attempt repository."""
    return DatabaseAttemptRepository(session_factory)


def get_insights_repository(
    attempt_repo: AttemptRepository = Depends(get_attempt_repository),
) -> InsightsRepository:
    """Provide the insights repository."""
    return attempt_repo  # type: ignore[return-value]


async def get_authenticated_user(
    request: Request,
    settings: Settings = Depends(get_app_settings),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> UserContext:
    """Resolve authenticated user strictly from HttpOnly session cookie in an isolated read session."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise AppError(
            code="UNAUTHORIZED",
            message="Authentication required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    with session_factory() as auth_db:
        resolved = get_session_with_user(auth_db, hash_session_token(raw_token))
        if resolved is None:
            raise AppError(
                code="SESSION_EXPIRED",
                message="Session expired. Sign in again.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        _session_row, user = resolved
        role: Literal["student", "teacher"] = (
            "teacher" if user.role == "teacher" else "student"
        )
        lang: Literal["en", "hi"] | None = (
            "hi" if user.language == "hi" else ("en" if user.language == "en" else None)
        )
        return UserContext(
            user_id=str(user.id),
            role=role,
            name=user.name or user.email.split("@")[0],
            language=lang,
        )


async def get_current_user(
    request: Request,
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    settings: Settings = Depends(get_app_settings),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    attempt_repo: AttemptRepository = Depends(get_attempt_repository),
) -> UserContext:
    """Resolve current user via HttpOnly session cookie (header fallback for unit tests only)."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token:
        with session_factory() as auth_db:
            resolved = get_session_with_user(auth_db, hash_session_token(raw_token))
            if resolved is None:
                raise AppError(
                    code="SESSION_EXPIRED",
                    message="Session expired. Sign in again.",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                )
            _session_row, user = resolved
            role: Literal["student", "teacher"] = (
                "teacher" if user.role == "teacher" else "student"
            )
            lang: Literal["en", "hi"] | None = (
                "hi"
                if user.language == "hi"
                else ("en" if user.language == "en" else None)
            )
            return UserContext(
                user_id=str(user.id),
                role=role,
                name=user.name or user.email.split("@")[0],
                language=lang,
            )

    # Header identity fallback is strictly scoped to isolated unit tests with InMemoryAttemptRepository.
    if settings.app_env == "test" and isinstance(
        attempt_repo, InMemoryAttemptRepository
    ):
        user_id = (
            x_user_id.strip() if x_user_id and x_user_id.strip() else "student-local"
        )
        role = "teacher" if x_user_role == "teacher" else "student"
        return UserContext(user_id=user_id, role=role)

    raise AppError(
        code="UNAUTHORIZED",
        message="Authentication required.",
        status_code=status.HTTP_401_UNAUTHORIZED,
    )


def get_tutor_service(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> TutorService:
    """Provide per-app TutorService configured with server-side Gemini settings."""
    key_val = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
    sig = (
        key_val,
        settings.gemini_model,
        settings.gemini_timeout_seconds,
        settings.gemini_grounded_hints,
        settings.app_env,
        settings.gemini_max_concurrency,
    )
    cached_sig = getattr(request.app.state, "_tutor_service_sig", None)
    cached_svc = getattr(request.app.state, "_tutor_service", None)
    if cached_svc is not None and cached_sig == sig:
        return cached_svc
    service = TutorService(settings=settings)
    request.app.state._tutor_service = service
    request.app.state._tutor_service_sig = sig
    return service


def get_attempt_service(
    repository: AttemptRepository = Depends(get_attempt_repository),
    insights_repository: InsightsRepository = Depends(get_insights_repository),
    tutor_service: TutorService = Depends(get_tutor_service),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> AttemptService:
    """Provide AttemptService wired to the active AttemptRepository, InsightsRepository, and TutorService."""
    return AttemptService(
        repository=repository,
        insights_repository=insights_repository,
        tutor_service=tutor_service,
        session_factory=None if isinstance(repository, InMemoryAttemptRepository) else session_factory,
    )


def get_email_service(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> EmailService:
    """Provide per-app EmailService configured from server-side settings."""
    sig = (
        settings.email_provider,
        settings.app_env,
        settings.email_from_address,
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_username,
        settings.resend_api_key.get_secret_value() if settings.resend_api_key else "",
    )
    cached_sig = getattr(request.app.state, "_email_service_sig", None)
    cached_svc = getattr(request.app.state, "_email_service", None)
    if cached_svc is not None and cached_sig == sig:
        return cached_svc
    service = EmailService(settings=settings)
    request.app.state._email_service = service
    request.app.state._email_service_sig = sig
    return service


def get_oauth_service(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> OAuthProviderService:
    """Provide per-app OAuthProviderService configured from server-side settings."""
    cached = getattr(request.app.state, "_oauth_service", None)
    if isinstance(cached, OAuthProviderService):
        return cached
    service = OAuthProviderService(settings=settings)
    request.app.state._oauth_service = service
    return service


def get_authenticated_session(
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db_session),
) -> tuple[UserSession, User]:
    """Resolve active DB session row and User via HttpOnly session cookie."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise AppError(
            code="UNAUTHORIZED",
            message="Authentication required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    resolved = get_session_with_user(db, hash_session_token(raw_token))
    if resolved is None:
        raise AppError(
            code="SESSION_EXPIRED",
            message="Session expired. Sign in again.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return resolved


def get_insights_service(
    repository: InsightsRepository = Depends(get_insights_repository),
) -> InsightsService:
    """Provide InsightsService wired to the active InsightsRepository."""
    return InsightsService(repository=repository)
