"""Application configuration loaded from environment variables (and an optional .env file)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_DEFAULT_SECRET = "dev-insecure-secret-change-me"
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    app_env: str = Field(default="development")
    app_name: str = Field(default="IIT Ropar Facility Booking")

    # Signs the short-lived OAuth state cookie.
    app_secret_key: str = Field(default=INSECURE_DEFAULT_SECRET)

    # Read database URL from environment variables.
    database_url: str = Field(...)

    # Separate database used by pytest.
    test_database_url: str = Field(
        default="postgresql+psycopg://postgres:postgres@localhost:5432/facility_booking_test"
    )

    database_connect_timeout: int = Field(default=5, ge=1)

    # Comma-separated list of browser origins allowed to call the API.
    frontend_url: str = Field(
        default="https://facility-booking-iitrpr.vercel.app"
    )

    # Google OAuth.
    google_client_id: str = Field(default="")
    google_client_secret: str = Field(default="")
    google_redirect_uri: str = Field(
        default="https://facility-booking-7u6b.onrender.com/api/v1/auth/callback"
    )

    iit_email_domain: str = Field(default="iitrpr.ac.in")

    # Sign-in sessions.
    session_ttl_hours: int = Field(default=168, ge=1)
    cookie_secure: bool = Field(default=False)

    # Development-only sign-in.
    dev_login_enabled: bool = Field(default=False)

    # Email notifications.
    email_backend: Literal["console", "smtp"] = Field(default="console")
    smtp_host: str = Field(default="")
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_starttls: bool = Field(default=True)
    email_from: str = Field(default="facility-booking@localhost")
    email_max_attempts: int = Field(default=3, ge=1, le=10)

    # Govt./PSU proof documents.
    upload_dir: str = Field(default="uploads")
    max_upload_mb: int = Field(default=5, ge=1, le=20)

    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.frontend_url.split(",")
            if origin.strip()
        ]

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        return path if path.is_absolute() else BACKEND_DIR / path

    @property
    def frontend_base_url(self) -> str:
        origins = self.cors_origins
        return (
            origins[0].rstrip("/")
            if origins
            else "https://facility-booking-iitrpr.vercel.app"
        )

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def dev_login_allowed(self) -> bool:
        return self.dev_login_enabled and self.app_env in (
            "development", "test"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()