"""Stage 8.4 §2.1, §2.3, §2.5: the event counts — the funnel for all tools and each tool, the Plus card and waitlist,
new and active accounts and the six tiles; the language filter where the data has a language."""
from datetime import date, datetime, timezone
from decimal import Decimal

from admin_rows import at, card, event, llm_call, profile, reading
from app.admin import queries
from app.admin.costs import CostItem
from app.admin.periods import Span, spans

D = date
TODAY = D(2026, 11, 20)
NOW = datetime(2026, 11, 20, 18, 0, tzinfo=timezone.utc)
WEEK, BEFORE = spans("7d", TODAY)  # 14–20.11 and 7–13.11


def tallies(db, lang="all"):
    with db.connect() as conn:
        return queries.event_tally(conn, WEEK, lang), queries.event_tally(conn, BEFORE, lang)


def test_the_funnel_for_all_tools_and_for_one(db):
    with db.connect() as conn:
        for name, tool in (("tool_view", "love"), ("tool_view", "love"), ("tool_view", "home"), ("draw_click", "love"),
                           ("cards_revealed", "love"), ("reading_shown", "love"), ("save_click", "love")):
            event(conn, D(2026, 11, 15), name, tool)
        event(conn, D(2026, 11, 15), "signup_done", method="email")
        event(conn, D(2026, 11, 10), "tool_view", "love")     # the previous week
        event(conn, D(2026, 11, 15), "tool_view", "love", lang="es")
        event(conn, D(2026, 11, 15), "night_open", "love")     # not a funnel step
    now, prev = tallies(db)
    block = queries.funnel(now, prev)
    assert block["steps"] == ["tool_view", "draw_click", "cards_revealed", "reading_shown", "save_click", "signup_done"]
    assert set(block["tools"]) == {"all", "home", "one_card", "yes_no", "love", "daily", "three_cards", "celtic_cross"}
    assert block["tools"]["all"]["tool_view"] == {"now": 4, "prev": 1}
    assert block["tools"]["all"]["signup_done"] == {"now": 1, "prev": 0}
    assert block["tools"]["love"] == {"tool_view": {"now": 3, "prev": 1}, "draw_click": {"now": 1, "prev": 0},
                                      "cards_revealed": {"now": 1, "prev": 0}, "reading_shown": {"now": 1, "prev": 0},
                                      "save_click": {"now": 1, "prev": 0}}  # no signup_done: it knows no tool
    assert block["tools"]["celtic_cross"]["tool_view"] == {"now": 0, "prev": 0}
    es_now, es_prev = tallies(db, "es")
    assert queries.funnel(es_now, es_prev)["tools"]["all"]["tool_view"] == {"now": 1, "prev": 0}


def test_the_period_edges_are_whole_utc_days(db):
    with db.connect() as conn:
        for day in (D(2026, 11, 13), D(2026, 11, 14), D(2026, 11, 20), D(2026, 11, 21)):
            event(conn, day, "reading_shown", "home", ms_from_draw=10)
    now, prev = tallies(db)
    assert (queries.count(now, "reading_shown"), queries.count(prev, "reading_shown")) == (2, 1)


def test_plus_views_by_place_and_new_waitlist_entries_follow_the_language(db):
    with db.connect() as conn:
        event(conn, D(2026, 11, 15), "plus_view", place="limit")
        event(conn, D(2026, 11, 15), "plus_view", place="limit", lang="es")
        event(conn, D(2026, 11, 16), "plus_view", place="diary")
        event(conn, D(2026, 11, 8), "plus_view", place="diary")
        for email, lang, day in (("a@example.com", "en", D(2026, 11, 15)), ("b@example.com", "es", D(2026, 11, 16)),
                                 ("c@example.com", "en", D(2026, 11, 9))):
            conn.execute("INSERT INTO plus_waitlist (email, lang, created_at) VALUES (%s, %s, %s)", (email, lang, at(day)))
        now, prev = queries.event_tally(conn, WEEK, "all"), queries.event_tally(conn, BEFORE, "all")
        assert queries.plus(conn, WEEK, BEFORE, "all", now, prev) == {
            "views": {"limit": {"now": 2, "prev": 0}, "diary": {"now": 1, "prev": 1}},
            "waitlist": {"now": 2, "prev": 1}}
        now, prev = queries.event_tally(conn, WEEK, "es"), queries.event_tally(conn, BEFORE, "es")
        assert queries.plus(conn, WEEK, BEFORE, "es", now, prev) == {
            "views": {"limit": {"now": 1, "prev": 0}, "diary": {"now": 0, "prev": 0}},
            "waitlist": {"now": 1, "prev": 0}}


def test_new_and_active_accounts(db):
    with db.connect() as conn:
        ana = profile(conn, D(2026, 11, 15))
        ben = profile(conn, D(2026, 11, 1))
        eva = profile(conn, D(2026, 11, 10))
        reading(conn, D(2026, 11, 15), ana)
        card(conn, D(2026, 11, 16), ana)              # Ana: active on two days
        card(conn, D(2026, 11, 20), ben)              # Ben: one day
        reading(conn, D(2026, 11, 20), ben, hour=1)   # the same day
        reading(conn, D(2026, 11, 11), eva)           # Eva: the week before
        reading(conn, D(2026, 11, 15))                # a guest: never an account
        card(conn, D(2026, 11, 15))
        assert (queries.new_accounts(conn, WEEK), queries.new_accounts(conn, BEFORE)) == (1, 1)
        assert queries.activity(conn, WEEK) == {"active": 2, "returning": 1}
        assert queries.activity(conn, BEFORE) == {"active": 1, "returning": 0}


def test_the_six_tiles(db):
    items = [CostItem("VPS", Decimal("30.00"), D(2026, 11, 1), None)]
    with db.connect() as conn:
        for lang in ("en", "en", "es", "es"):
            event(conn, D(2026, 11, 15), "reading_shown", "home", lang=lang, ms_from_draw=10)
        llm_call(conn, D(2026, 11, 15), 0.2)
        profile(conn, D(2026, 11, 15))
        money = queries.money(conn, WEEK, BEFORE, TODAY, NOW, 5.0, items, None)
        all_now, all_prev = queries.event_tally(conn, WEEK, "all"), queries.event_tally(conn, BEFORE, "all")
        en_now, en_prev = queries.event_tally(conn, WEEK, "en"), queries.event_tally(conn, BEFORE, "en")
        act_now, act_prev = queries.activity(conn, WEEK), queries.activity(conn, BEFORE)
        block = queries.tiles(conn, WEEK, BEFORE, act_now, act_prev, en_now, en_prev, all_now, all_prev, money)
    assert block == {
        "readings_shown": {"now": 2, "prev": 0},             # the page's language: EN
        "new_accounts": {"now": 1, "prev": 0},
        "active_accounts": {"now": 0, "prev": 0},
        "ai_usd": {"now": 0.2, "prev": 0.0},
        "cost_per_reading_usd": {"now": 0.05, "prev": None},  # 0.2 ÷ 4 readings of all languages; none before
        "total_usd": {"now": 7.2, "prev": 7.0},               # + 7 days of $30 / 30
    }
