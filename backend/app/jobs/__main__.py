"""Scheduler entry point.

python -m app.jobs once   # run all jobs once (use from a platform cron / scheduled job)
python -m app.jobs loop   # single long-running worker; runs every SCHEDULER_INTERVAL_SECONDS
"""

from __future__ import annotations

import json
import logging
import signal
import sys
import time

from app.core.config import get_settings
from app.core.logging import configure_logging, log_event
from app.db.session import session_factory
from app.services.jobs import run_all

log = logging.getLogger("safetypulse.jobs")
_stop = False


def _handle(_sig: int, _frame: object) -> None:
    global _stop
    _stop = True


def run_once() -> int:
    with session_factory()() as db:
        summary = run_all(db)
    print(json.dumps(summary, default=str))
    failed = [r for r in summary.get("runs", []) if r["status"] == "failed"]
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    settings = get_settings()
    settings.validate_for_runtime()
    configure_logging(settings.log_level)
    mode = argv[1] if len(argv) > 1 else "once"
    if mode == "once":
        return run_once()
    if mode == "loop":
        signal.signal(signal.SIGTERM, _handle)
        signal.signal(signal.SIGINT, _handle)
        log_event(log, "scheduler worker started", interval_seconds=settings.scheduler_interval_seconds)
        while not _stop:
            try:
                run_once()
            except Exception:  # keep the worker alive; failures are logged and recorded
                log.exception("scheduler iteration crashed")
            for _ in range(settings.scheduler_interval_seconds):
                if _stop:
                    break
                time.sleep(1)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
