"""Single source of time so that business rules can be tested against a fixed clock.

Instants are stored in UTC. Business dates (due dates, effective dates) are date-only values
interpreted in the workspace timezone (America/Edmonton by default).
"""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.config import get_settings

_override: datetime | None = None


def set_fixed_now(value: datetime | None) -> None:
    """Test hook: freeze (or release) the clock."""
    global _override
    if value is not None and value.tzinfo is None:
        raise ValueError("fixed clock must be timezone-aware")
    _override = value


def utcnow() -> datetime:
    if _override is not None:
        return _override.astimezone(UTC)
    fixed = get_settings().fixed_now
    if fixed is not None:
        return (fixed if fixed.tzinfo else fixed.replace(tzinfo=UTC)).astimezone(UTC)
    return datetime.now(UTC)


def local_today(tz_name: str) -> date:
    return utcnow().astimezone(ZoneInfo(tz_name)).date()


def local_day_bounds_utc(start: date, end_inclusive: date, tz_name: str) -> tuple[datetime, datetime]:
    """Inclusive start date and exclusive next-day end, converted to UTC instants."""
    tz = ZoneInfo(tz_name)
    lo = datetime.combine(start, time.min, tzinfo=tz).astimezone(UTC)
    hi = datetime.combine(end_inclusive + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
    return lo, hi


def local_date_of(instant: datetime, tz_name: str) -> date:
    return instant.astimezone(ZoneInfo(tz_name)).date()


def long_date(d: date) -> str:
    """Same form as the interface, for example Dec 27, 2026."""
    return f"{d:%b} {d.day}, {d.year}"


def add_months_clamped(anchor: date, months: int) -> date:
    """Add months to an anchor date, clamping to the month end.

    Always computed from the original anchor (not chained) so Jan 31 -> Feb 28/29 -> Mar 31
    does not drift.
    """
    month_index = anchor.month - 1 + months
    year = anchor.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(anchor.day, last_day))
