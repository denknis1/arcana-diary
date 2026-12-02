"""Stage 8.4 §2: the admin page's periods (UTC days) and what each is compared with."""
from datetime import date, datetime, timezone

import pytest

from app.admin.periods import PERIODS, Span, month_days, spans

D = date


def pair(period: str, today: date) -> tuple[tuple[date, date], tuple[date, date]]:
    now, prev = spans(period, today)
    return (now.start, now.end), (prev.start, prev.end)


def test_the_five_periods():
    assert PERIODS == ("today", "7d", "30d", "month", "prev_month")


@pytest.mark.parametrize("period, today, now, prev", [
    ("today", D(2026, 12, 1), (D(2026, 12, 1), D(2026, 12, 1)), (D(2026, 11, 30), D(2026, 11, 30))),
    ("7d", D(2026, 12, 1), (D(2026, 11, 25), D(2026, 12, 1)), (D(2026, 11, 18), D(2026, 11, 24))),
    ("30d", D(2026, 12, 1), (D(2026, 11, 2), D(2026, 12, 1)), (D(2026, 10, 3), D(2026, 11, 1))),
    ("month", D(2026, 12, 10), (D(2026, 12, 1), D(2026, 12, 10)), (D(2026, 11, 1), D(2026, 11, 10))),
    # the same number of days of the previous month, cut at its end
    ("month", D(2027, 3, 31), (D(2027, 3, 1), D(2027, 3, 31)), (D(2027, 2, 1), D(2027, 2, 28))),
    ("month", D(2027, 1, 1), (D(2027, 1, 1), D(2027, 1, 1)), (D(2026, 12, 1), D(2026, 12, 1))),
    ("prev_month", D(2026, 12, 1), (D(2026, 11, 1), D(2026, 11, 30)), (D(2026, 10, 1), D(2026, 10, 31))),
    ("prev_month", D(2027, 1, 15), (D(2026, 12, 1), D(2026, 12, 31)), (D(2026, 11, 1), D(2026, 11, 30))),
    ("prev_month", D(2027, 3, 3), (D(2027, 2, 1), D(2027, 2, 28)), (D(2027, 1, 1), D(2027, 1, 31))),
])
def test_each_period_and_the_one_it_is_compared_with(period, today, now, prev):
    assert pair(period, today) == (now, prev)


def test_an_unknown_period_is_refused():
    with pytest.raises(ValueError):
        spans("year", D(2026, 12, 1))


def test_a_span_counts_its_days_and_gives_utc_bounds():
    span = Span(D(2026, 11, 30), D(2026, 12, 1))
    assert span.days == 2 and span.dates() == [D(2026, 11, 30), D(2026, 12, 1)]
    assert span.bounds() == (datetime(2026, 11, 30, tzinfo=timezone.utc), datetime(2026, 12, 2, tzinfo=timezone.utc))
    assert span.as_json() == {"from": "2026-11-30", "to": "2026-12-01", "days": 2}


def test_month_days():
    assert [month_days(D(2027, m, 1)) for m in (1, 2, 4)] == [31, 28, 30]
    assert month_days(D(2028, 2, 10)) == 29
