"""Scheduled jobs inside the web process, for hosting without a separate worker.

A run starts as soon as the process does, so anything that fell due while the service was asleep is
caught up on wake. The jobs work from dates and dedupe keys, not from missed ticks, and the database
lock in ``run_all`` keeps two instances from running them at the same time.
"""

from __future__ import annotations

import logging
import threading
import time

from app.core.config import get_settings
from app.core.logging import log_event
from app.db.session import session_factory
from app.services.jobs import run_all

log = logging.getLogger("safetypulse.jobs")


class JobThread:
    def __init__(self, interval: float | None = None, poll: float = 5.0) -> None:
        self.interval = interval if interval is not None else get_settings().scheduler_interval_seconds
        self.poll = min(poll, self.interval)
        self.runs = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="scheduled-jobs", daemon=True)

    def start(self) -> None:
        log_event(log, "in-process scheduler started", interval_seconds=self.interval)
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        self._thread.join(timeout)

    def _loop(self) -> None:
        last: float | None = None
        while not self._stop.is_set():
            # Wall clock on purpose: after the host suspends the process, the next check runs overdue work.
            now = time.time()
            if last is None or now - last >= self.interval or now < last:
                last = now
                self._run()
            self._stop.wait(self.poll)

    def _run(self) -> None:
        try:
            with session_factory()() as db:
                run_all(db)
        except Exception:  # the web service must keep serving; the next interval tries again
            log.exception("scheduler run crashed")
        self.runs += 1
