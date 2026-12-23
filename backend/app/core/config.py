"""Application settings loaded from environment variables (see .env.example)."""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_SECRETS = {
    "",
    "change-me",
    "changeme",
    "replace-with-a-long-random-string",
    "local-development-secret-not-for-production",
    "dev-only-change-me",
}


def normalize_database_url(value: str) -> str:
    """Accept the connection string a PostgreSQL host shows and return one for the psycopg 3 driver.

    Neon's pooled endpoint runs in transaction mode, which is unsuitable for migrations. The app keeps
    its own small pool, so a pooled Neon host is replaced by the matching direct host.
    """
    url = value.strip().strip("'\"")
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix) :]
            break
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host.endswith(".neon.tech") and "-pooler." in host:
        url = urlunsplit(parts._replace(netloc=parts.netloc.replace("-pooler.", ".", 1)))
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://safetypulse:safetypulse_local_only@localhost:5433/safetypulse"
    session_secret: str = "local-development-secret-not-for-production"  # noqa: S105 (rejected in production)
    # Falls back to RENDER_EXTERNAL_URL (set by the host), then to the local address
    public_base_url: str = ""
    render_external_url: str = ""
    secure_cookies: bool | None = None

    # Demo workspace limits (configurable; defaults follow the product requirements)
    demo_session_ttl: int = Field(default=120, description="Inactivity timeout in minutes")
    demo_session_absolute_hours: int = 24
    demo_max_records: int = 100
    demo_max_exports_per_hour: int = 10
    demo_max_writes_per_hour: int = 600
    demo_sessions_per_ip_per_hour: int = 30
    demo_max_active_workspaces: int = Field(default=200, description="Site-wide cap that bounds database storage")
    # Header holding the visitor address, set by the host's edge. Empty: use the connecting address.
    client_ip_header: str = ""
    workspace_timezone: str = "America/Edmonton"

    # Scheduled jobs
    recurrence_horizon_days: int = 60
    due_reminder_days: int = 7
    document_review_reminder_days: str = "30,7"
    scheduler_interval_seconds: int = 900
    run_jobs_in_web: bool = Field(default=False, description="Run jobs in the web process when there is no worker")
    run_migrations_on_start: bool = False

    # Reporting
    export_row_limit: int = 5000
    document_review_horizon_days: int = 30

    # Development/test only: freeze the application clock (rejected in production)
    fixed_now: datetime | None = None

    static_dir: str | None = None
    log_level: str = "INFO"

    @field_validator("database_url")
    @classmethod
    def _database_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @model_validator(mode="after")
    def _public_base_url(self) -> Settings:
        if not self.public_base_url.strip():
            self.public_base_url = self.render_external_url.strip() or "http://localhost:8010"
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def cookies_secure(self) -> bool:
        if self.secure_cookies is not None:
            return self.secure_cookies
        return self.is_production

    @property
    def doc_review_reminder_offsets(self) -> list[int]:
        return sorted({int(x) for x in self.document_review_reminder_days.split(",") if x.strip()}, reverse=True)

    def validate_for_runtime(self) -> None:
        """Refuse to start production with unsafe settings."""
        if not self.is_production:
            return
        problems: list[str] = []
        if self.session_secret.strip().lower() in PLACEHOLDER_SECRETS or len(self.session_secret) < 32:
            problems.append("SESSION_SECRET must be a non-placeholder value of at least 32 characters")
        if self.fixed_now is not None:
            problems.append("FIXED_NOW is a development/test setting and is not allowed in production")
        if not self.public_base_url.startswith("https://"):
            problems.append("PUBLIC_BASE_URL must use https in production")
        if self.secure_cookies is False:
            problems.append("SECURE_COOKIES cannot be disabled in production")
        if not self.database_url.startswith("postgresql+psycopg://"):
            problems.append("DATABASE_URL must be a PostgreSQL connection string (postgresql://...)")
        elif any(p in self.database_url for p in ("safetypulse_local_only", ":change-me@")):
            problems.append("DATABASE_URL is missing or uses a placeholder password")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
