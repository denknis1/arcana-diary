"""Stage 8.4 §2.1, §2.2, §5.2: the money block — AI spend by day and purpose, by model, today against the daily
ceiling, the month's forecast, the fixed costs; finished days from llm_daily, the rest live from llm_calls."""
from datetime import date, datetime, timezone
from decimal import Decimal

from admin_rows import llm_call, llm_day
from app.admin import queries
from app.admin.costs import CostItem
from app.admin.periods import Span, spans

D = date
TODAY = D(2026, 11, 20)
NOW = datetime(2026, 11, 20, 18, 0, tzinfo=timezone.utc)


def rows(db, span):
    with db.connect() as conn:
        return queries.llm_rows(conn, span)


def test_a_finished_day_comes_from_its_total_and_a_day_without_one_from_the_calls(db):
    with db.connect() as conn:
        llm_day(conn, D(2026, 11, 18), 0.5)             # rolled up: llm_daily wins over its calls
        llm_call(conn, D(2026, 11, 18), 0.01)
        llm_call(conn, D(2026, 11, 19), 0.02)           # not rolled up yet: counted live
        llm_call(conn, D(2026, 11, 20), 0.03, hour=1)   # today
        llm_call(conn, D(2026, 11, 21), 0.04, hour=0)   # after the span
    got = {(r["day"], float(r["cost_usd"])) for r in rows(db, Span(D(2026, 11, 18), TODAY))}
    assert got == {(D(2026, 11, 18), 0.5), (D(2026, 11, 19), 0.02), (D(2026, 11, 20), 0.03)}


def test_spend_by_day_has_every_day_and_every_purpose(db):
    with db.connect() as conn:
        llm_day(conn, D(2026, 11, 19), 0.25, purpose="followup")
        llm_call(conn, TODAY, 0.01)
        llm_call(conn, TODAY, 0.002, purpose="guard")
        llm_call(conn, TODAY, None, purpose="daily")  # a call without a price counts as 0
    bars = queries.by_day(rows(db, Span(D(2026, 11, 18), TODAY)), Span(D(2026, 11, 18), TODAY))
    zero = {p: 0.0 for p in queries.PURPOSES}
    assert bars == [{"day": "2026-11-18", **zero, "total": 0.0},
                    {"day": "2026-11-19", **zero, "followup": 0.25, "total": 0.25},
                    {"day": "2026-11-20", **zero, "reader": 0.01, "guard": 0.002, "total": 0.012}]


def test_the_models_table(db):
    with db.connect() as conn:
        llm_day(conn, D(2026, 11, 19), 0.3, calls=3, tokens=(300, 150))
        llm_call(conn, TODAY, 0.1, tokens=(100, 50))
        llm_call(conn, TODAY, 0.05, model="claude-sonnet-5-5", tokens=(10, 5))
    assert queries.by_model(rows(db, Span(D(2026, 11, 19), TODAY))) == [
        {"model": "claude-haiku-5-5", "calls": 4, "tokens_in": 400, "tokens_out": 200, "usd": 0.4, "usd_per_call": 0.1},
        {"model": "claude-sonnet-5-5", "calls": 1, "tokens_in": 10, "tokens_out": 5, "usd": 0.05, "usd_per_call": 0.05}]


def test_the_forecast_adds_the_average_of_the_last_seven_finished_days(db):
    with db.connect() as conn:
        llm_day(conn, D(2026, 11, 1), 1.0)        # in the month, not in the last 7 days
        for day in range(13, 20):                  # 13..19.11: 0.7 in all, 0.1 a day
            llm_day(conn, D(2026, 11, day), 0.1)
        llm_day(conn, D(2026, 11, 12), 5.0)        # 8 days ago: in the month only
        llm_call(conn, TODAY, 0.3)
        assert queries.forecast(conn, TODAY, Decimal("30")) == {
            "month_spent_usd": 7.0, "avg_day_usd": 0.1, "days_left": 10, "forecast_usd": 8.0, "budget_usd": 30.0}
        assert queries.forecast(conn, D(2026, 11, 30), None)["days_left"] == 0
        assert queries.forecast(conn, TODAY, None)["budget_usd"] is None


def test_the_money_block_with_today_against_the_daily_ceiling_and_the_fixed_costs(db):
    now, prev = spans("7d", TODAY)
    items = [CostItem("VPS", Decimal("30.00"), D(2026, 11, 1), None)]
    with db.connect() as conn:
        llm_day(conn, D(2026, 11, 13), 0.4)      # the previous 7 days
        llm_day(conn, D(2026, 11, 19), 0.5)
        llm_call(conn, TODAY, 0.25, hour=0)
        llm_call(conn, D(2026, 11, 19), 9.0)      # yesterday's calls: not today's spend (and llm_daily has the 19th)
        block = queries.money(conn, now, prev, TODAY, NOW, 5.0, items, None)
    assert block["ai_usd"] == {"now": 0.75, "prev": 0.4}
    assert block["today"] == {"spent_usd": 0.25, "limit_usd": 5.0}
    assert [b["day"] for b in block["by_day"]] == [f"2026-11-{d}" for d in range(14, 21)]
    assert block["fixed"] == {"items": [{"name": "VPS", "usd_month": 30.0, "from": "2026-11-01", "to": None,
                                         "usd_period": {"now": 7.0, "prev": 7.0}}],
                              "total_usd": {"now": 7.0, "prev": 7.0}}
