import unittest
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domain.calendar import BusinessCalendar, calendar_days_between
from app.domain.clock import FixedClock, SystemClock, file_stamp, format_date, format_datetime
from app.domain.models import ValidationError
from app.domain.pagination import Page, PageParams

SCL = ZoneInfo("America/Santiago")


class ClockTests(unittest.TestCase):
    def test_fixed_clock_today_uses_timezone(self) -> None:
        clock = FixedClock(datetime(2026, 1, 10, 1, 0, tzinfo=UTC), "America/Santiago")
        self.assertEqual(clock.today(), date(2026, 1, 9))  # 22:00 on the 9th in Santiago (UTC-3)
        clock.advance(timedelta(hours=5))
        self.assertEqual(clock.today(), date(2026, 1, 10))

    def test_system_clock_is_aware_utc(self) -> None:
        self.assertEqual(SystemClock("America/Santiago").now().utcoffset(), timedelta(0))

    def test_formatting_moves_to_local_time(self) -> None:
        t = datetime(2026, 1, 10, 1, 5, 9, tzinfo=UTC)
        self.assertEqual(format_date(t, SCL), "09-01-2026")
        self.assertEqual(format_datetime(t, SCL), "09-01-2026 22:05")
        self.assertEqual(file_stamp(t, SCL), "20260109_220509")
        self.assertEqual(format_date(date(2026, 1, 10), SCL), "10-01-2026")


class PaginationTests(unittest.TestCase):
    def test_offset_and_validation(self) -> None:
        self.assertEqual(PageParams(page=3, page_size=10).offset, 20)
        with self.assertRaises(ValidationError):
            PageParams(page=0)
        with self.assertRaises(ValidationError):
            PageParams(dir="up")  # type: ignore[arg-type]

    def test_from_list_and_map(self) -> None:
        page = Page.from_list(list(range(5)), PageParams(page=2, page_size=2)).map(str)
        self.assertEqual((page.items, page.total), (["2", "3"], 5))


class CalendarTests(unittest.TestCase):
    def setUp(self) -> None:
        # 2026-01-12 is a Monday; holiday on Tuesday the 13th.
        self.cal = BusinessCalendar.for_timezone("America/Santiago", [date(2026, 1, 13)])

    def test_business_days(self) -> None:
        self.assertEqual(
            self.cal.add_business_days(date(2026, 1, 9), 1), date(2026, 1, 12)
        )  # Fri -> Mon
        self.assertEqual(
            self.cal.add_business_days(date(2026, 1, 12), 1), date(2026, 1, 14)
        )  # skips holiday
        self.assertEqual(self.cal.add_business_days(date(2026, 1, 14), -1), date(2026, 1, 12))
        self.assertEqual(self.cal.business_days_between(date(2026, 1, 9), date(2026, 1, 14)), 2)

    def test_business_time(self) -> None:
        fri_late = datetime(2026, 1, 9, 17, 0, tzinfo=SCL)
        self.assertEqual(
            self.cal.add_business_hours(fri_late, 2), datetime(2026, 1, 12, 10, 0, tzinfo=SCL)
        )
        sat = datetime(2026, 1, 10, 12, 0, tzinfo=SCL)
        self.assertEqual(
            self.cal.next_business_instant(sat), datetime(2026, 1, 12, 9, 0, tzinfo=SCL)
        )
        self.assertEqual(
            self.cal.business_hours_between(fri_late, datetime(2026, 1, 12, 10, 0, tzinfo=SCL)), 2
        )
        self.assertEqual(self.cal.workday, timedelta(hours=9))
        self.assertTrue(self.cal.in_business_hours(datetime(2026, 1, 12, 9, 0, tzinfo=SCL)))
        self.assertFalse(self.cal.in_business_hours(datetime(2026, 1, 12, 18, 0, tzinfo=SCL)))

    def test_naive_instant_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            self.cal.in_business_hours(datetime(2026, 1, 12, 9, 0))  # noqa: DTZ001

    def test_custom_hours_and_days_between(self) -> None:
        cal = BusinessCalendar.for_timezone("UTC", start=time(8), end=time(12))
        self.assertEqual(cal.workday, timedelta(hours=4))
        self.assertIsNone(calendar_days_between(None, date(2026, 1, 1)))
        self.assertEqual(calendar_days_between(date(2026, 1, 1), date(2026, 1, 4)), 3)


if __name__ == "__main__":
    unittest.main()
