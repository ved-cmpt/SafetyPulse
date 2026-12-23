"""Container entry point: check settings, optionally migrate, then serve on $PORT.

With RUN_MIGRATIONS_ON_START=true the process waits for the database (a free database may need a few
seconds to wake) and applies migrations before it listens. A failed migration rolls back and stops the
start, so the host keeps the previous version online. Everything happens in one process: on a small
instance, importing the application a second time would double the time it takes to wake up.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.logging import configure_logging, log_event

log = logging.getLogger("safetypulse.start")
ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def wait_for_database(url: str, attempts: int = 12, delay: float = 5.0) -> None:
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 10})
    for attempt in range(1, attempts + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except OperationalError:
            log_event(log, "database not reachable yet", logging.WARNING, attempt=attempt)
            if attempt == attempts:
                raise SystemExit("The database is not reachable. Check DATABASE_URL.") from None
            time.sleep(delay)


def main() -> None:
    settings = get_settings()
    settings.validate_for_runtime()
    configure_logging(settings.log_level)
    if settings.run_migrations_on_start:
        wait_for_database(settings.database_url)
        command.upgrade(Config(str(ALEMBIC_INI)), "head")
        log_event(log, "migrations applied")
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",  # noqa: S104 (inside a container)
        port=int(os.environ.get("PORT", "8080")),
        proxy_headers=True,
        server_header=False,
    )


if __name__ == "__main__":
    main()
