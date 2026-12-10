"""Business calendar: Monday to Friday, `start`-`end` local time, minus holidays.

Every business deadline (due dates, SLAs, "N days before" alerts) goes through this class.
It is pure: holidays are injected (load them from a table or a list; Chile's change every
year, so the template ships none). Build one with `BusinessCalendar.for_timezone(name, ...)`.

- `add_business_days(d, n)`: day `d` does not count; returns the n-th business day after it
  (n=0 -> `d`). Friday + 1 -> Monday (unless it is a holiday).
- `business_time_between(a, b)`: time inside business hours between two instants.
- `add_business_time(t, duration)`: instant when `duration` of business time has passed
  since `t`; outside business hours the clock starts at the next opening.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domain.models import ValidationError

_MAX_ITERATIONS = 3660  # 10 years: hard bound against loops


@dataclass(frozen=True, slots=True)
class BusinessCalendar:
    holidays: frozenset[date] = field(default_factory=frozenset)
    start: time = time(9, 0)
    end: time = time(18, 0)
    tz: ZoneInfo = field(default_factory=lambda: ZoneInfo("UTC"))

    @classmethod
    def for_timezone(
        cls,
        timezone: str,
        holidays: Iterable[date] = (),
        *,
        start: time = time(9, 0),
        end: time = time(18, 0),
    ) -> BusinessCalendar:
        return cls(holidays=frozenset(holidays), start=start, end=end, tz=ZoneInfo(timezone))

    # --- days ------------------------------------------------------------------
    @property
    def workday(self) -> timedelta:
        """Length of one business day (9 h by default)."""
        return datetime.combine(date.min, self.end) - datetime.combine(date.min, self.start)

    def is_business_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def next_business_day(self, d: date, *, include: bool = False) -> date:
        return self._walk(d, 1, include)

    def previous_business_day(self, d: date, *, include: bool = False) -> date:
        return self._walk(d, -1, include)

    def _walk(self, d: date, step: int, include: bool) -> date:
        current = d if include else d + timedelta(days=step)
        for _ in range(_MAX_ITERATIONS):
            if self.is_business_day(current):
                return current
            current += timedelta(days=step)
        raise ValidationError("No hay días hábiles en el horizonte del calendario")

    def add_business_days(self, d: date, n: int) -> date:
        step = 1 if n >= 0 else -1
        current = d
        for _ in range(abs(n)):
            current = self._walk(current, step, False)
        return current

    def subtract_business_days(self, d: date, n: int) -> date:
        return self.add_business_days(d, -n)

    def business_days_between(self, since: date, until: date) -> int:
        """Business days `d` with `since < d <= until` (negative if `until < since`)."""
        if until < since:
            return -self.business_days_between(until, since)
        if (until - since).days > _MAX_ITERATIONS:
            raise ValidationError("Rango de fechas demasiado amplio")
        total, current = 0, since + timedelta(days=1)
        while current <= until:
            total += self.is_business_day(current)
            current += timedelta(days=1)
        return total

    # --- instants --------------------------------------------------------------
    def _local(self, t: datetime) -> datetime:
        if t.tzinfo is None:
            raise ValidationError("Se requiere un instante con zona horaria")
        return t.astimezone(self.tz)

    def _opening(self, d: date) -> datetime:
        return datetime.combine(d, self.start, tzinfo=self.tz)

    def _closing(self, d: date) -> datetime:
        return datetime.combine(d, self.end, tzinfo=self.tz)

    def in_business_hours(self, t: datetime) -> bool:
        local = self._local(t)
        d = local.date()
        return self.is_business_day(d) and self._opening(d) <= local < self._closing(d)

    def next_business_instant(self, t: datetime) -> datetime:
        """`t` if it is inside business hours; otherwise the next opening."""
        local = self._local(t)
        d = local.date()
        if self.is_business_day(d):
            if local < self._opening(d):
                return self._opening(d)
            if local < self._closing(d):
                return local
        return self._opening(self.next_business_day(d))

    def business_time_between(self, a: datetime, b: datetime) -> timedelta:
        """Business time between `a` and `b` (negative if `b < a`)."""
        ia, ib = self._local(a), self._local(b)
        if ib < ia:
            return -self.business_time_between(b, a)
        if (ib.date() - ia.date()).days > _MAX_ITERATIONS:
            raise ValidationError("Rango de fechas demasiado amplio")
        total, d = timedelta(0), ia.date()
        while d <= ib.date():
            if self.is_business_day(d):
                since, until = max(ia, self._opening(d)), min(ib, self._closing(d))
                if until > since:
                    total += until - since
            d += timedelta(days=1)
        return total

    def business_hours_between(self, a: datetime, b: datetime) -> float:
        return self.business_time_between(a, b).total_seconds() / 3600

    def add_business_time(self, since: datetime, duration: timedelta) -> datetime:
        if duration < timedelta(0):
            raise ValidationError("La duración debe ser positiva")
        cursor, remaining = self.next_business_instant(since), duration
        for _ in range(_MAX_ITERATIONS):
            available = self._closing(cursor.date()) - cursor
            if remaining <= available:
                return cursor + remaining
            remaining -= available
            cursor = self._opening(self.next_business_day(cursor.date()))
        raise ValidationError("Duración fuera del horizonte del calendario")

    def add_business_hours(self, since: datetime, hours: float) -> datetime:
        return self.add_business_time(since, timedelta(hours=hours))


def calendar_days_between(since: date | None, until: date | None) -> int | None:
    """Calendar days from `since` to `until`, to show a stored date as age ("N days ago") or
    countdown ("due in N days"; negative once past). It only informs: a deadline's state is
    moved by a job, never derived from this number."""
    if since is None or until is None:
        return None
    return (until - since).days
