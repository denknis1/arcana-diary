"""Stage 8.4 §2.4, §2.6: retention (returning accounts, newcomers coming back, the Card of the Day, reminders, month
summaries, "did it come true?") and quality (the reader's timings, refusals, the fallback share, redirects)."""
import uuid
from datetime import date

from admin_rows import card, event, llm_call, profile, reading
from app import repo
from app.admin import queries
from app.admin.periods import spans

D = date
TODAY = D(2026, 11, 20)
WEEK, BEFORE = spans("7d", TODAY)       # 14–20.11 and 7–13.11
MONTH, LAST = spans("prev_month", TODAY)  # October against September


def block(db, now=WEEK, prev=BEFORE, lang="all"):
    with db.connect() as conn:
        return queries.retention(conn, now, prev, TODAY, queries.activity(conn, now), queries.activity(conn, prev),
                                 queries.event_tally(conn, now, lang), queries.event_tally(conn, prev, lang),
                                 queries.event_tally(conn, now, "all"), queries.event_tally(conn, prev, "all"))


def test_an_empty_database_is_all_zeros(db):
    got = block(db)
    assert got["returning"] == {"now": 0, "prev": 0}
    assert got["newcomers"]["d1_7"] == {"eligible": {"now": 0, "prev": 0}, "returned": {"now": 0, "prev": 0}}
    assert got["push"] == {"subscribed_accounts": 0, "subscribed_guests": 0, "enabled": {"now": 0, "prev": 0},
                           "clicks": {"now": 0, "prev": 0}}
    assert got["outcomes"] == {a: {"now": 0, "prev": 0} for a in ("yes", "partly", "no")}


def test_newcomers_count_only_when_their_window_has_ended(db):
    with db.connect() as conn:
        early = profile(conn, D(2026, 10, 1))   # October: both windows over by 20.11
        reading(conn, D(2026, 10, 3), early)    # day 2: back within 1–7
        reading(conn, D(2026, 10, 20), early)   # day 19: back within 8–30
        quiet = profile(conn, D(2026, 10, 10))  # never back
        reading(conn, D(2026, 10, 10), quiet)   # its own first day does not count
        late = profile(conn, D(2026, 10, 25))   # 25.10 + 30 = 24.11: the 8–30 window is still open
        card(conn, D(2026, 10, 28), late)
    got = block(db, MONTH, LAST)["newcomers"]
    assert got["d1_7"] == {"eligible": {"now": 3, "prev": 0}, "returned": {"now": 2, "prev": 0}}
    assert got["d8_30"] == {"eligible": {"now": 2, "prev": 0}, "returned": {"now": 1, "prev": 0}}
    with db.connect() as conn:  # created 15.11: no window over yet — the page says "too early"
        profile(conn, D(2026, 11, 15))
    assert block(db)["newcomers"]["d1_7"]["eligible"] == {"now": 0, "prev": 0}


def test_cards_of_the_day_reminders_summaries_and_outcomes(db):
    user = uuid.uuid4()
    with db.connect() as conn:
        card(conn, D(2026, 11, 15), user, felt="yes")
        card(conn, D(2026, 11, 16), user)
        card(conn, D(2026, 11, 16))                   # a guest
        card(conn, D(2026, 11, 9))                    # a guest, the week before
        for (column, owner), endpoint in zip((("user_id", user), ("guest_id", uuid.uuid4()), ("guest_id", uuid.uuid4())),
                                             ("https://push.example/a", "https://push.example/b", "https://push.example/c")):
            conn.execute(f"INSERT INTO push_subscriptions ({column}, endpoint, p256dh, auth, lang, tz, hour, created_at,"
                         " active_at) VALUES (%s, %s, 'k', 'a', 'en', 'UTC', 8, now(), now())", (owner, endpoint))
        event(conn, D(2026, 11, 15), "push_enabled", "daily", lang="es")
        event(conn, D(2026, 11, 15), "push_click")
        event(conn, D(2026, 11, 15), "summary_create")
        event(conn, D(2026, 11, 15), "summary_create", lang="es")
        event(conn, D(2026, 11, 15), "outcome_answered", after_days=7, answer="yes")
        event(conn, D(2026, 11, 15), "outcome_answered", lang="es", after_days=30, answer="partly")
        event(conn, D(2026, 11, 10), "outcome_answered", after_days=7, answer="no")
    got = block(db, lang="en")
    assert got["daily"] == {"accounts": {"now": 2, "prev": 0}, "guests": {"now": 1, "prev": 1},
                            "felt": {"now": 1, "prev": 0}, "guests_partial": False}
    # reminders know no language filter; summaries and outcomes do
    assert got["push"] == {"subscribed_accounts": 1, "subscribed_guests": 2, "enabled": {"now": 1, "prev": 0},
                           "clicks": {"now": 1, "prev": 0}}
    assert got["summaries"] == {"now": 1, "prev": 0}
    assert got["outcomes"] == {"yes": {"now": 1, "prev": 0}, "partly": {"now": 0, "prev": 0},
                               "no": {"now": 0, "prev": 1}}
    assert block(db)["outcomes"]["partly"] == {"now": 1, "prev": 0}
    assert block(db)["returning"] == {"now": 1, "prev": 0}


def test_guest_cards_older_than_60_days_are_marked_partial(db):
    assert block(db, *spans("30d", TODAY))["daily"]["guests_partial"] is False  # back to 22.09: 59 days
    assert block(db, *spans("prev_month", TODAY))["daily"]["guests_partial"] is True  # September


def test_the_reader_timings_refusals_fallbacks_and_redirects(db):
    with db.connect() as conn:
        for first, total in ((100, 1000), (200, 2000), (300, 3000), (400, 4000), (500, 5000)):
            llm_call(conn, D(2026, 11, 15), ms=(first, total))
        llm_call(conn, D(2026, 11, 15), purpose="guard", ms=(9000, 9000))  # not the reader
        llm_call(conn, D(2026, 11, 15), refusal="cyber")
        llm_call(conn, D(2026, 11, 16), refusal="cyber")
        llm_call(conn, D(2026, 11, 10), refusal="bio")
        for lang, shown in (("en", "model"), ("en", "fallback"), ("en", "crisis"), ("es", "fallback"), ("en", None)):
            reading(conn, D(2026, 11, 15), lang=lang, shown=shown)
        conn.execute("INSERT INTO readings_daily (day, lang, kind, answer_shown, n) VALUES"
                     " ('2026-11-08', 'en', 'three', 'model', 3), ('2026-11-08', 'en', 'three', 'fallback', 1)")
        for group, lang in (("redirect_money", "en"), ("redirect_money", "en"), ("crisis", "es"), ("ok", "en")):
            repo.count_guard_event(conn, D(2026, 11, 15), lang, group, "model")
        repo.count_guard_event(conn, D(2026, 11, 9), "en", "redirect_person", "model")
        got = queries.quality(conn, WEEK, BEFORE, "all")
        en = queries.quality(conn, WEEK, BEFORE, "en")
    assert got["latency_ms"] == {"first_token": {"p50": {"now": 300, "prev": None}, "p90": {"now": 460, "prev": None}},
                                 "total": {"p50": {"now": 3000, "prev": None}, "p90": {"now": 4600, "prev": None}}}
    assert got["refusals"] == [{"category": "cyber", "now": 2, "prev": 0}, {"category": "bio", "now": 0, "prev": 1}]
    assert got["fallback"] == {"fallback": {"now": 2, "prev": 1}, "answered": {"now": 3, "prev": 4}}
    assert en["fallback"] == {"fallback": {"now": 1, "prev": 1}, "answered": {"now": 2, "prev": 4}}
    assert got["redirects"] == {"money": {"now": 2, "prev": 0}, "topic": {"now": 0, "prev": 0},
                                "person": {"now": 0, "prev": 1}, "crisis": {"now": 1, "prev": 0}}
    assert en["redirects"]["crisis"] == {"now": 0, "prev": 0}
    assert en["latency_ms"] == got["latency_ms"]  # no language in llm_calls: the filter does not apply


def test_a_rolled_day_hides_the_live_readings_of_that_day_under_every_language(db):
    with db.connect() as conn:
        conn.execute("INSERT INTO readings_daily (day, lang, kind, answer_shown, n) VALUES"
                     " ('2026-11-15', 'en', 'three', 'model', 2)")
        for lang in ("en", "en", "en", "es", "es"):
            reading(conn, D(2026, 11, 15), lang=lang)  # live rows of the rolled day: not counted again
        reading(conn, D(2026, 11, 16), lang="es")      # a day without a rolled row: the live rows fill it
        reading(conn, D(2026, 11, 16), lang="en")
        assert queries.shown(conn, WEEK, "all") == {"model": 4}  # 2 rolled + 2 live of the 16th
        assert queries.shown(conn, WEEK, "en") == {"model": 3}
        assert queries.shown(conn, WEEK, "es") == {"model": 1}   # the live Spanish rows of the 15th stay hidden
