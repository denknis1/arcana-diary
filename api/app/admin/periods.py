"""Stage 8.4 §2: the admin page's periods and the periods they are compared with. Days are UTC days; a span is
inclusive at both ends.

- today: today, compared with yesterday;
- 7d / 30d: the last 7 / 30 days with today, compared with the 7 / 30 days before them;
- month: from the 1st to today, compared with the same number of days of the previous month (cut at its end: 31.03
  is compared with 1.02–28.02);
- prev_month: the whole previous month, compared with the month before it.
"""
import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

PERIODS = ("today", "7d", "30d", "month", "prev_month")
LANGS = ("all", "en", "es")
DEFAULT_PERIOD = "7d"
DEFAULT_LANG = "all"


@dataclass(frozen=True)
class Span:
    start: date  # the first day
    end: date    # the last day

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def dates(self) -> list[date]:
        return [self.start + timedelta(days=i) for i in range(self.days)]

    def bounds(self) -> tuple[datetime, datetime]:
        """[the first day 00:00 UTC, the day after the last 00:00 UTC) for timestamp columns."""
        return (datetime.combine(self.start, time(0), tzinfo=timezone.utc),
                datetime.combine(self.end + timedelta(days=1), time(0), tzinfo=timezone.utc))

    def as_json(self) -> dict:
        return {"from": self.start.isoformat(), "to": self.end.isoformat(), "days": self.days}


def month_days(day: date) -> int:
    return calendar.monthrange(day.year, day.month)[1]


def month_start(day: date) -> date:
    return day.replace(day=1)


def previous_month_start(day: date) -> date:
    return month_start(month_start(day) - timedelta(days=1))


def spans(period: str, today: date) -> tuple[Span, Span]:
    """(the period, the period it is compared with); ValueError for a key outside PERIODS."""
    if period == "today":
        return Span(today, today), Span(today - timedelta(days=1), today - timedelta(days=1))
    if period in ("7d", "30d"):
        n = 7 if period == "7d" else 30
        start = today - timedelta(days=n - 1)
        return Span(start, today), Span(start - timedelta(days=n), start - timedelta(days=1))
    if period == "month":
        first = month_start(today)
        prev_first = previous_month_start(today)
        prev_end = min(prev_first + timedelta(days=today.day - 1), first - timedelta(days=1))
        return Span(first, today), Span(prev_first, prev_end)
    if period == "prev_month":
        first = previous_month_start(today)
        end = month_start(today) - timedelta(days=1)
        before = previous_month_start(first)
        return Span(first, end), Span(before, first - timedelta(days=1))
    raise ValueError(f"unknown period {period!r}")
