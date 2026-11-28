"""Stage 8.2 §3: the pure Insights helpers (app/insights.py) and the queries behind them (app/repo.py)."""
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import threading

import psycopg
import pytest

from app import insights, repo
from app.cards import load_cards
from app.config import load_settings
from helpers import T0, make_reading

MX = ZoneInfo("America/Mexico_City")
CARDS = load_cards(load_settings({}).content_dir)
ANA = uuid.UUID("8b2c0000-0000-4000-8000-000000000001")
STALE = timedelta(seconds=180)


def test_outcomes_count_every_mark_and_list_topics_from_two():
    rows = [{"topic": "love", "outcome": "yes", "n": 2}, {"topic": "love", "outcome": "no", "n": 1},
            {"topic": "work", "outcome": "partly", "n": 1}, {"topic": None, "outcome": "yes", "n": 3},
            {"topic": "self", "outcome": "no", "n": 2}]
    stats = insights.outcome_stats(rows)
    assert (stats["marked"], stats["yes"], stats["partly"], stats["no"]) == (9, 5, 1, 3)
    assert stats["by_topic"] == [{"topic": "love", "marked": 3, "yes": 2, "partly": 0, "no": 1},
                                 {"topic": "self", "marked": 2, "yes": 0, "partly": 0, "no": 2}]  # work: one mark
    assert insights.outcome_stats([]) == {"marked": 0, "yes": 0, "partly": 0, "no": 0, "by_topic": []}


def test_a_reading_waits_for_its_mark_from_the_seventh_local_day():
    made = datetime(2026, 11, 20, 5, 30, tzinfo=timezone.utc)  # 23:30 on the 19th in Mexico City
    row = {"outcome": None, "answer_shown": "model", "created_at": made}
    assert insights.outcome_opens_on(made, MX) == date(2026, 11, 26)
    assert insights.waiting([row], date(2026, 11, 25), MX) == []
    assert insights.waiting([row], date(2026, 11, 26), MX) == [row]
    marked, crisis, unanswered = ({**row, "outcome": "yes"}, {**row, "answer_shown": "crisis"},
                                  {**row, "answer_shown": None})
    assert insights.waiting([marked, crisis, unanswered], date(2026, 12, 20), MX) == []
    assert len(insights.waiting([row] * 8, date(2026, 12, 1), MX)) == 5


def test_the_local_month_is_two_local_midnights():
    start, end = insights.month_bounds(date(2026, 12, 1), MX)
    assert (start.astimezone(timezone.utc), end.astimezone(timezone.utc)) == (
        datetime(2026, 12, 1, 6, tzinfo=timezone.utc), datetime(2027, 1, 1, 6, tzinfo=timezone.utc))


def card(card_id: str, reversed_: bool = False, position: str = "card") -> dict:
    return {"card_id": card_id, "position": position, "reversed": reversed_}


def test_cards_of_the_month_top_five_by_count_then_deck_order_suits_and_reversed():
    readings = [{"cards": [card("cups-02-two"), card("major-18-moon", True), card("wands-01-ace")]},
                {"cards": [card("major-18-moon")]}]
    draws = [{"card_id": "swords-03-three", "reversed": True}, {"card_id": "pentacles-10-ten", "reversed": False},
             {"card_id": "cups-02-two", "reversed": False}, {"card_id": "major-00-fool", "reversed": False}]
    month = insights.month_cards(readings, draws, CARDS.deck, CARDS.order)
    assert (month["readings"], month["daily"], month["total"], month["reversed"]) == (2, 4, 8, 2)
    # the Moon and the Two of Cups twice; then the Fool, the Ace of Wands and the Three of Swords by deck order
    assert month["top"] == [("major-18-moon", 2), ("cups-02-two", 2), ("major-00-fool", 1), ("wands-01-ace", 1),
                            ("swords-03-three", 1)]
    assert month["suits"] == {"major": 3, "cups": 2, "pentacles": 1, "swords": 1, "wands": 1}
    empty = insights.month_cards([], [], CARDS.deck, CARDS.order)
    assert (empty["total"], empty["top"], sum(empty["suits"].values())) == (0, [], 0)


NOW = datetime(2026, 11, 28, 18, tzinfo=timezone.utc)


@pytest.mark.parametrize("first, today, readings, daily, row, expected", [
    (date(2026, 9, 1), date(2026, 11, 28), 9, 30, None, "locked"),
    (date(2026, 10, 1), date(2026, 11, 2), 3, 0, None, "ready"),            # the previous month: at once
    (date(2026, 10, 1), date(2026, 11, 2), 2, 6, None, "too_few"),
    (date(2026, 10, 1), date(2026, 11, 2), 0, 7, None, "ready"),
    (date(2026, 11, 1), date(2026, 11, 24), 5, 20, None, "too_early"),      # the current month from the 25th
    (date(2026, 11, 1), date(2026, 11, 25), 5, 20, None, "ready"),
    (date(2026, 12, 1), date(2026, 11, 28), 0, 0, None, "too_few"),
    (date(2026, 11, 1), date(2026, 11, 28), 3, 0, {"text": "Done.", "started_at": None, "attempts": 1}, "written"),
    (date(2026, 11, 1), date(2026, 11, 28), 3, 0, {"text": None, "started_at": NOW - timedelta(seconds=30),
                                                    "attempts": 1}, "writing"),
    (date(2026, 11, 1), date(2026, 11, 28), 3, 0, {"text": None, "started_at": NOW - timedelta(minutes=5),
                                                    "attempts": 1}, "ready"),     # a stale claim is free again
    (date(2026, 11, 1), date(2026, 11, 28), 3, 0, {"text": None, "started_at": None, "attempts": 3}, "used_up"),
])
def test_summary_state(first, today, readings, daily, row, expected):
    assert insights.summary_state(first, today, readings, daily, row, NOW, STALE, 3) == expected


def test_a_future_month_with_enough_cards_is_too_early():
    assert insights.summary_state(date(2026, 12, 1), date(2026, 11, 28), 3, 0, None, NOW, STALE, 3) == "too_early"
    assert insights.summary_opens_on(date(2026, 11, 1)) == date(2026, 11, 25)


# --- the queries ---

def add_reading(conn, minutes_ago: int, **kwargs) -> dict:
    reading = make_reading(user_id=ANA, expires_at=None, now=T0 - timedelta(minutes=minutes_ago), **kwargs)
    repo.insert_reading(conn, reading)
    return reading


def test_month_readings_give_only_the_allowed_fields_of_answered_readings(db):
    with db.connect() as conn:
        kept = add_reading(conn, 10)
        repo.save_answer(conn, kept["id"], {"model": {"headline": "SECRET-ANSWER"}, "fallback": None}, "model", "m", "v")
        conn.execute("UPDATE readings SET note = 'NOTE-1', outcome = 'yes' WHERE id = %s", (kept["id"],))
        crisis = add_reading(conn, 20)
        repo.save_crisis(conn, crisis["id"], "m", "v")
        add_reading(conn, 30)  # no answer yet
        other = make_reading(user_id=uuid.uuid4(), expires_at=None)
        repo.insert_reading(conn, other)
        repo.save_answer(conn, other["id"], {"model": {}, "fallback": None}, "model", "m", "v")
        rows = repo.month_readings(conn, ANA, T0 - timedelta(days=1), T0 + timedelta(days=1))
    assert len(rows) == 1 and set(rows[0]) == {"created_at", "kind", "topic", "question", "cards", "verdict",
                                               "guard_group", "guard_source"}
    assert "NOTE-1" not in str(rows) and "SECRET-ANSWER" not in str(rows) and "'yes'" not in str(rows)


def test_month_draws_give_the_card_only(db):
    with db.connect() as conn:
        conn.execute("INSERT INTO daily_draws (user_id, day, card_id, reversed, felt, note, noted_at) VALUES"
                     " (%s, '2026-11-03', 'major-18-moon', true, 'yes', 'NOTE-2', %s)", (ANA, T0))
        conn.execute("INSERT INTO daily_draws (user_id, day, card_id, reversed) VALUES (%s, '2026-12-01',"
                     " 'major-00-fool', false)", (ANA,))
        rows = repo.month_draws(conn, ANA, date(2026, 11, 1), date(2026, 12, 1))
    assert rows == [{"day": date(2026, 11, 3), "card_id": "major-18-moon", "reversed": True}]


def test_outcome_counts_per_topic(db):
    with db.connect() as conn:
        for outcome, topic in (("yes", "love"), ("yes", "love"), ("no", None), (None, "love")):
            reading = add_reading(conn, 5, topic=topic)
            conn.execute("UPDATE readings SET outcome = %s WHERE id = %s", (outcome, reading["id"]))
        rows = repo.outcome_counts(conn, ANA)
    assert [dict(r) for r in rows] == [{"topic": "love", "outcome": "yes", "n": 2},
                                      {"topic": None, "outcome": "no", "n": 1}]


def test_a_month_summary_is_claimed_once_and_a_failure_keeps_the_month_open(db):
    month = date(2026, 11, 1)
    with db.connect() as conn:
        assert repo.claim_summary(conn, ANA, month, "en", T0, 3) is True
        assert repo.claim_summary(conn, ANA, month, "en", T0 + timedelta(seconds=10), 3) is False  # being written
        repo.release_summary(conn, ANA, month, T0)  # the model failed: not used
        assert repo.claim_summary(conn, ANA, month, "es", T0 + timedelta(seconds=20), 3) is True
        assert repo.save_summary(conn, ANA, month, "My month.", "fake", "summary.es.v1", T0) is True
        assert repo.save_summary(conn, ANA, month, "Again.", "fake", "summary.es.v1", T0) is False
        assert repo.claim_summary(conn, ANA, month, "en", T0 + timedelta(hours=1), 3) is False  # written: never again
        row = repo.get_summary(conn, ANA, month)
    assert (row["text"], row["lang"], row["attempts"], row["started_at"]) == ("My month.", "es", 2, None)


def test_a_stale_claim_is_free_again_and_attempts_are_bounded(db):
    month = date(2026, 10, 1)
    with db.connect() as conn:
        assert repo.claim_summary(conn, ANA, month, "en", T0, 3)
        assert repo.claim_summary(conn, ANA, month, "en", T0 + timedelta(minutes=4), 3)  # a crashed generation
        repo.release_summary(conn, ANA, month, T0 + timedelta(minutes=4))
        assert repo.claim_summary(conn, ANA, month, "en", T0 + timedelta(minutes=5), 3)
        repo.release_summary(conn, ANA, month, T0 + timedelta(minutes=5))
        assert repo.claim_summary(conn, ANA, month, "en", T0 + timedelta(minutes=6), 3) is False  # three were used
        assert repo.get_summary(conn, ANA, month)["attempts"] == 3


def test_two_parallel_claims_of_the_same_month_give_one_generation(db):
    """Race safety: the second transaction waits on the primary key and then finds the month taken."""
    month = date(2026, 11, 1)
    first = psycopg.connect(db.url, autocommit=False)
    second = psycopg.connect(db.url, autocommit=False)
    try:
        assert repo.claim_summary(first, ANA, month, "en", T0, 3) is True  # not committed yet
        result = {}
        worker = threading.Thread(target=lambda: result.setdefault(
            "second", repo.claim_summary(second, ANA, month, "en", T0, 3)))
        worker.start()
        worker.join(0.5)
        assert worker.is_alive()  # waiting for the first transaction
        first.commit()
        worker.join(5)
        second.commit()
        assert result == {"second": False}
    finally:
        first.close()
        second.close()
