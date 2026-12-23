"""Application settings loaded from environment variables (see .env.example)."""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_SECRETS = {
    "",
    "change-me",
    "changeme",
    "replace-with-a-long-random-string",
    "local-development-secret-not-for-production",
    "dev-only-change-me",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://safetypulse:safetypulse_local_only@localhost:5433/safetypulse"
    session_secret: str = "local-development-secret-not-for-production"  # noqa: S105 (rejected in production)
    public_base_url: str = "http://localhost:8080"
    secure_cookies: bool | None = None

    # Demo workspace limits (configurable; defaults follow the product requirements)
    demo_session_ttl: int = Field(default=120, description="Inactivity timeout in minutes")
    demo_session_absolute_hours: int = 24
    demo_max_records: int = 100
    demo_max_exports_per_hour: int = 10
    demo_max_writes_per_hour: int = 600
    demo_sessions_per_ip_per_hour: int = 30
    workspace_timezone: str = "America/Edmonton"

    # Scheduled jobs
    recurrence_horizon_days: int = 60
    due_reminder_days: int = 7
    document_review_reminder_days: str = "30,7"
    scheduler_interval_seconds: int = 900

    # Reporting
    export_row_limit: int = 5000
    document_review_horizon_days: int = 30

    # Development/test only: freeze the application clock (rejected in production)
    fixed_now: datetime | None = None

    static_dir: str | None = None
    log_level: str = "INFO"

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
        if "safetypulse_local_only" in self.database_url:
            problems.append("DATABASE_URL uses the local placeholder password")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
