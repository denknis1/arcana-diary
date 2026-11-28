"""Stage 8.2 §3: GET /api/insights — "did it come true?", the readings waiting for a mark, the cards of the month and
the summary's state; signed in only; the free months are the calendar's."""
import uuid
from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest

from app import repo
from app.config import load_settings
from app.db import Database, split_sql
from conftest import make_api
from helpers import bearer, make_reading

MX = "America/Mexico_City"
ANA = uuid.UUID("8b2d0000-0000-4000-8000-000000000001")
BEN = uuid.UUID("8b2d0000-0000-4000-8000-000000000002")


def insights(api, user=ANA, **params):
    response = api.client.get("/api/insights", params={"lang": "en", "tz": MX, **params}, headers=bearer(user))
    assert response.status_code == 200, response.text
    return response.json()


def reading_at(api, when: datetime, user=ANA, outcome=None, shown="model", **kwargs) -> dict:
    reading = make_reading(user_id=user, expires_at=None, now=when, **kwargs)
    with api.db.connect() as conn:
        repo.insert_reading(conn, reading)
        if shown == "crisis":
            repo.save_crisis(conn, reading["id"], "m", "v")
        elif shown:
            repo.save_answer(conn, reading["id"], {"model": {"headline": "H."}, "fallback": None}, shown, "m", "v")
        conn.execute("UPDATE readings SET outcome = %s WHERE id = %s", (outcome, reading["id"]))
    return reading


def draw(api, day: date, card_id: str, reversed_=False, user=ANA) -> None:
    with api.db.connect() as conn:
        conn.execute("INSERT INTO daily_draws (user_id, day, card_id, reversed) VALUES (%s, %s, %s, %s)",
                     (user, day, card_id, reversed_))


def test_a_guest_is_asked_to_sign_in(api):
    response = api.client.get("/api/insights", params={"lang": "en"})
    assert (response.status_code, response.json()) == (401, {"reason": "sign_in"})


def test_an_empty_diary(api):
    body = insights(api)
    assert (body["today"], body["month"], body["months"], body["locked"]) == (
        "2026-11-20", "2026-11", ["2026-10", "2026-11"], False)
    assert body["outcomes"] == {"marked": 0, "yes": 0, "partly": 0, "no": 0, "by_topic": []}
    assert body["waiting"] == [] and body["cards"]["total"] == 0 and body["cards"]["top"] == []
    assert body["summary"] == {"state": "too_few", "opens_on": None, "text": None, "lang": None, "created_at": None}


def test_outcomes_over_all_time_and_by_topic_from_two_marks(api):
    now = api.clock()
    for days, outcome, topic in ((200, "yes", "love"), (100, "no", "love"), (40, "partly", "work"), (9, "yes", None),
                                 (8, None, "love")):
        reading_at(api, now - timedelta(days=days), outcome=outcome, topic=topic)
    reading_at(api, now - timedelta(days=50), user=BEN, outcome="yes")
    outcomes = insights(api)["outcomes"]
    assert (outcomes["marked"], outcomes["yes"], outcomes["partly"], outcomes["no"]) == (4, 2, 1, 1)
    assert outcomes["by_topic"] == [{"topic": "love", "marked": 2, "yes": 1, "partly": 0, "no": 1}]


def test_waiting_for_a_mark_newest_first_from_the_seventh_local_day_at_most_five(api):
    now = api.clock()  # 12:00 on 20.11 in Mexico City
    made = [reading_at(api, now - timedelta(days=days), question=f"Q{days}?") for days in (13, 12, 11, 10, 9, 8, 7)]
    reading_at(api, now - timedelta(days=6), question="Too new?")
    reading_at(api, now - timedelta(days=20), question="Marked?", outcome="yes")
    reading_at(api, now - timedelta(days=21), shown="crisis")
    waiting = insights(api)["waiting"]
    assert [w["question"] for w in waiting] == ["Q7?", "Q8?", "Q9?", "Q10?", "Q11?"]
    assert waiting[0]["id"] == str(made[-1]["id"]) and waiting[0]["outcome"] is None
    assert set(waiting[0]) == {"id", "created_at", "lang", "kind", "topic", "question", "headline", "answer_shown",
                               "cards", "outcome", "has_note", "followups"}  # the diary list's own item


def test_marking_from_the_list_is_the_diarys_own_mark(api):
    reading = reading_at(api, api.clock() - timedelta(days=10))
    assert len(insights(api)["waiting"]) == 1
    patch = api.client.patch(f"/api/diary/{reading['id']}", json={"outcome": "partly"}, headers=bearer(ANA))
    assert patch.status_code == 200
    body = insights(api)
    assert body["waiting"] == [] and body["outcomes"]["partly"] == 1


def test_only_the_free_diary_list_can_wait(api):
    """The diary shows the newest 10 (stage 4.4b §5): an older, hidden reading is not offered for a mark here."""
    now = api.clock()
    reading_at(api, now - timedelta(days=30), question="Hidden?")
    for n in range(10):
        reading_at(api, now - timedelta(days=1, minutes=n))
    assert insights(api)["waiting"] == []


def test_cards_of_the_local_month_from_readings_and_cards_of_the_day(api):
    # 23:30 on 31.10 in Mexico City is 05:30 on 1.11 UTC: an October reading for this person
    late_october = datetime(2026, 11, 1, 5, 30, tzinfo=timezone.utc)
    reading_at(api, late_october)
    reading_at(api, datetime(2026, 11, 2, 18, tzinfo=timezone.utc))  # the Fool, the Moon reversed, the Two of Cups
    reading_at(api, datetime(2026, 11, 3, 18, tzinfo=timezone.utc), shown=None)  # never answered: left out
    draw(api, date(2026, 11, 5), "major-18-moon", True)
    draw(api, date(2026, 11, 6), "swords-10-ten")
    draw(api, date(2026, 10, 31), "major-00-fool")
    cards = insights(api)["cards"]
    assert (cards["readings"], cards["daily"], cards["total"], cards["reversed"]) == (1, 2, 5, 2)
    assert cards["top"][0] == {"card_id": "major-18-moon", "name": "The Moon", "count": 2}
    assert [c["card_id"] for c in cards["top"]] == ["major-18-moon", "major-00-fool", "cups-02-two", "swords-10-ten"]
    assert cards["suits"] == {"major": 3, "cups": 1, "pentacles": 0, "swords": 1, "wands": 0}
    october = insights(api, month="2026-10", lang="es")["cards"]
    assert (october["readings"], october["daily"]) == (1, 1)
    assert october["top"][0] == {"card_id": "major-00-fool", "name": "El Loco", "count": 2}


def test_an_older_month_is_locked_and_a_bad_month_is_422(api):
    reading_at(api, datetime(2026, 9, 10, 18, tzinfo=timezone.utc), outcome="yes")
    body = insights(api, month="2026-09")
    assert body["locked"] is True and body["cards"] is None and body["summary"]["state"] == "locked"
    assert body["outcomes"]["marked"] == 1  # all time, whatever the month
    for bad in ("2026-13", "26-11", "２０２６-11", "1999-01"):
        response = api.client.get("/api/insights", params={"lang": "en", "month": bad}, headers=bearer(ANA))
        assert (response.status_code, response.json()) == (422, {"reason": "invalid", "fields": ["month"]}), bad


def test_the_summary_state_and_a_written_summary(api):
    for day in range(1, 8):
        draw(api, date(2026, 10, day), "major-18-moon")
    assert insights(api)["summary"]["state"] == "too_few"
    assert insights(api, month="2026-10")["summary"]["state"] == "ready"  # the previous month: at once
    for n in range(3):
        reading_at(api, datetime(2026, 11, 2 + n, 18, tzinfo=timezone.utc))
    november = insights(api)["summary"]
    assert (november["state"], november["opens_on"]) == ("too_early", "2026-11-25")  # the 20th: from the 25th
    api.clock.advance(days=5)  # 25.11, 12:00 in Mexico City
    assert insights(api)["summary"]["state"] == "ready"
    with api.db.connect() as conn:
        repo.claim_summary(conn, ANA, date(2026, 10, 1), "es", api.clock(), 3)
        repo.save_summary(conn, ANA, date(2026, 10, 1), "Mi mes.", "fake-reader", "summary.es.v1", api.clock())
    october = insights(api, month="2026-10")["summary"]
    assert (october["state"], october["text"], october["lang"]) == ("written", "Mi mes.", "es")


def test_the_insights_count_against_the_card_of_the_day_limit(api):
    for _ in range(30):
        insights(api)
    response = api.client.get("/api/insights", params={"lang": "en"}, headers=bearer(ANA))
    assert (response.status_code, response.json()) == (429, {"reason": "rate"})


@pytest.fixture
def db_before_010(pg_url):
    """The live database before stage 8.2: migrations 001-009 only."""
    name = f"pre010_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_url, autocommit=True) as conn:
        conn.execute(f"CREATE DATABASE {name}")
    database = Database(pg_url.rsplit("/", 1)[0] + "/" + name)
    with database.connect() as conn:
        for path in sorted(load_settings({}).migrations_dir.glob("00[1-9]_*.sql")):
            for statement in split_sql(path.read_text(encoding="utf-8")):
                conn.execute(statement)
    yield database
    with psycopg.connect(pg_url, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE {name} WITH (FORCE)")


def test_before_010_the_insights_answer_503_not_500(db_before_010):
    api = make_api(db_before_010)
    response = api.client.get("/api/insights", params={"lang": "en"}, headers=bearer(ANA))
    assert (response.status_code, response.json()) == (503, {"reason": "db"})
