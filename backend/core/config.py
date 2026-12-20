"""Server-side application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Typed backend configuration; secrets stay server-side only."""

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "AxiomArc API"
    app_env: Literal["development", "test", "production"] = "development"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    # Server-only Gemini Developer API settings (never exposed to clients)
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = 35.0
    gemini_grounded_hints: bool = False
    gemini_max_concurrency: int = 8

    # Database & bounded connection-pool settings
    database_url: str | None = None
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_pool_timeout: int = 30
    db_pool_recycle: int = 300
    session_cookie_name: str = "axiomarc_session"
    pending_2fa_cookie_name: str = "axiomarc_pending_2fa"
    session_ttl_hours: int = 24
    teacher_invite_code: SecretStr | None = None
    auth_challenge_secret: SecretStr | None = None
    frontend_base_url: str = "http://localhost:5173"
    app_base_url: str = "http://127.0.0.1:8000"

    # Optional server-side OAuth 2.0 / OIDC provider credentials (never exposed as secrets)
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: SecretStr | None = None
    google_oauth_redirect_uri: str | None = None

    facebook_oauth_app_id: str | None = None
    facebook_oauth_app_secret: SecretStr | None = None
    facebook_oauth_redirect_uri: str | None = None

    # Optional transactional email delivery for Email 2-Step Verification
    email_provider: Literal["disabled", "smtp", "resend", "memory"] = "disabled"
    email_from_address: str = "no-reply@axiomarc.app"
    email_from_name: str = "AxiomArc"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = True
    resend_api_key: SecretStr | None = None

    # Verification / security policy timers
    otp_ttl_seconds: int = 300
    otp_max_attempts: int = 5
    otp_resend_cooldown_seconds: int = 60
    recent_auth_window_seconds: int = 600

    # Per-process sliding-window rate limits (production multi-instance deploys enforce via Cloud Armor / Redis)
    rate_limit_enabled: bool = True
    rate_limit_auth_fail_per_min: int = 10
    rate_limit_register_per_min: int = 60
    rate_limit_join_fail_per_min: int = 12
    rate_limit_class_create_per_min: int = 30
    rate_limit_math_check_per_min: int = 120
    rate_limit_extract_per_min: int = 20
    rate_limit_ai_chat_per_min: int = 60

    def resolved_database_url(self, default_url: str) -> str:
        """Return configured database URL, isolating test runs in-memory by default."""
        if self.database_url and self.database_url.strip():
            url = self.database_url.strip()
            if url.startswith("postgres://"):
                return "postgresql+psycopg://" + url[len("postgres://") :]
            if url.startswith("postgresql://"):
                return "postgresql+psycopg://" + url[len("postgresql://") :]
            return url
        if self.app_env == "test":
            return "sqlite:///:memory:"
        return default_url

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator(
        "gemini_api_key",
        "teacher_invite_code",
        "auth_challenge_secret",
        "google_oauth_client_secret",
        "facebook_oauth_app_secret",
        "smtp_password",
        "resend_api_key",
        mode="before",
    )
    @classmethod
    def _empty_secret_to_none(cls, value: str | SecretStr | None) -> str | SecretStr | None:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    def has_gemini_key(self) -> bool:
        """Return whether a non-empty Gemini API key is configured."""
        return bool(self.gemini_api_key and self.gemini_api_key.get_secret_value().strip())

    def has_google_oauth(self) -> bool:
        """Return whether Google OAuth client ID and secret are configured."""
        return bool(
            self.google_oauth_client_id
            and self.google_oauth_client_id.strip()
            and self.google_oauth_client_secret
            and self.google_oauth_client_secret.get_secret_value().strip()
        )

    def has_facebook_oauth(self) -> bool:
        """Return whether Facebook OAuth app ID and secret are configured."""
        return bool(
            self.facebook_oauth_app_id
            and self.facebook_oauth_app_id.strip()
            and self.facebook_oauth_app_secret
            and self.facebook_oauth_app_secret.get_secret_value().strip()
        )

    def has_email_delivery(self) -> bool:
        """Return whether real or test-captured transactional email delivery is configured."""
        if self.email_provider == "memory":
            return self.app_env != "production"
        if self.email_provider == "smtp":
            return bool(self.smtp_host and self.smtp_host.strip())
        if self.email_provider == "resend":
            return bool(
                self.resend_api_key and self.resend_api_key.get_secret_value().strip()
            )
        return False


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
