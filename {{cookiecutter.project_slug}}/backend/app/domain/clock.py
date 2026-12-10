"""Clock port plus local-time formatting.

Instants are stored and passed around as timezone-aware UTC `datetime`s. What a person
reads (files, PDFs, emails, alerts) is shown in the project timezone (`APP_TIMEZONE`).
Code that needs "now" takes a `Clock` so tests can freeze time with `FixedClock`.
A naive `datetime` is taken as UTC. Calendar dates (`date`) are never shifted.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo


class Clock(Protocol):
    @property
    def tz(self) -> ZoneInfo: ...

    def now(self) -> datetime:
        """Current instant, timezone-aware UTC."""
        ...

    def today(self) -> date:
        """Current calendar date in the project timezone."""
        ...


class SystemClock:
    def __init__(self, timezone: str = "UTC") -> None:
        self.tz = ZoneInfo(timezone)

    def now(self) -> datetime:
        return datetime.now(UTC)

    def today(self) -> date:
        return datetime.now(self.tz).date()


class FixedClock:
    """Test twin: time stands still until `advance` or `set` moves it."""

    def __init__(self, now: datetime, timezone: str = "UTC") -> None:
        self.tz = ZoneInfo(timezone)
        self._now = _aware(now)

    def now(self) -> datetime:
        return self._now

    def today(self) -> date:
        return self._now.astimezone(self.tz).date()

    def advance(self, delta: timedelta) -> None:
        self._now += delta

    def set(self, now: datetime) -> None:
        self._now = _aware(now)


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def to_local(value: datetime, tz: ZoneInfo) -> datetime:
    """The same instant in `tz` (naive -> UTC first)."""
    return _aware(value).astimezone(tz)


def format_date(value: date | datetime, tz: ZoneInfo) -> str:
    """`dd-mm-yyyy`; a datetime is moved to local time first."""
    if isinstance(value, datetime):
        value = to_local(value, tz)
    return value.strftime("%d-%m-%Y")


def format_datetime(value: datetime, tz: ZoneInfo, *, seconds: bool = False) -> str:
    """`dd-mm-yyyy hh:mm` (24 h) in local time; with `seconds`, `hh:mm:ss`."""
    return to_local(value, tz).strftime("%d-%m-%Y %H:%M:%S" if seconds else "%d-%m-%Y %H:%M")


def file_stamp(value: datetime, tz: ZoneInfo) -> str:
    """`yyyymmdd_hhmmss` in local time, for file names that never collide."""
    return to_local(value, tz).strftime("%Y%m%d_%H%M%S")
