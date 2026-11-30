"""Stage 8.2 §2: "Earlier on this topic" under the answer — the reader's own selection (repo.topic_history), at most
3, newest first, with the owner's mark; only for a signed-in owner and a reading with a topic; never a model call."""
import uuid

from app import repo
from app.reader import flow
from helpers import bearer, guest_headers, post_reading
from test_api_memory import ANA, BEN, MX, past

LOVE = {"kind": "three", "topic": "love", "question": "How can I open up more?", "tz": MX}


def create(api, headers=None, **body):
    response = post_reading(api.client, headers=headers, **{**LOVE, **body})
    assert response.status_code == 201, response.text
    return response.json()


def test_a_signed_in_reading_lists_up_to_three_earlier_readings_newest_first(api):
    for minutes in (400, 300, 200, 100):
        past(api, minutes, topic="love")
    with api.db.connect() as conn:
        conn.execute("UPDATE readings SET outcome = 'yes' WHERE question = 'Question 200?'")
    body = create(api, headers=bearer(ANA))
    earlier = body["earlier"]
    assert len(earlier) == 3
    with api.db.connect() as conn:
        ids = {r["question"]: str(r["id"]) for r in conn.execute("SELECT id, question FROM readings")}
    assert [e["id"] for e in earlier] == [ids["Question 100?"], ids["Question 200?"], ids["Question 300?"]]
    assert [e["outcome"] for e in earlier] == [None, "yes", None]
    assert earlier[0]["kind"] == "three" and earlier[0]["created_at"].startswith("2026-11-20T16:20:00")
    assert earlier[0]["cards"][1] == {"card_id": "major-18-moon", "position": "present", "reversed": True,
                                      "name": "The Moon"}
    assert set(earlier[0]) == {"id", "created_at", "kind", "cards", "outcome"}  # no question, answer or note
    assert api.reader.calls == []  # the block is drawn by the site: no model call


def test_the_block_follows_the_readers_selection_exactly(api):
    """Same account and topic, answered, group ok, a checked question; never a crisis, another account or topic,
    a redirected or an unchecked question, or a reading without an answer."""
    keep = past(api, 500, topic="love", shown="fallback")
    past(api, 450, topic="love", question=False, guard_source=None)  # no question: nothing to check, it stays
    for kwargs in ({"shown": "crisis"}, {"shown": None}, {"user": BEN}, {"topic": "work"},
                   {"guard_group": "redirect_person"}, {"guard_source": "timeout"}, {"guard_source": None}):
        past(api, 300, **{"topic": "love", **kwargs})
    body = create(api, headers=bearer(ANA))
    with api.db.connect() as conn:
        reader = repo.topic_history(conn, ANA, "love", api.clock(), uuid.UUID(body["id"]), 5,
                                    "id, created_at")  # the reader's own selection
    assert [e["id"] for e in body["earlier"]] == [str(r["id"]) for r in reversed(reader)]
    assert len(body["earlier"]) == 2 and body["earlier"][1]["id"] == str(keep["id"])


def test_the_block_is_the_newest_three_of_what_the_reader_got(api):
    for minutes in range(60, 0, -10):
        past(api, minutes, topic="love")
    body = create(api, headers=bearer(ANA))
    api.client.get(f"/api/readings/{body['id']}/stream", headers=bearer(ANA))
    history = api.reader.stream_calls()[-1]["messages"][0]["content"].split("<reading")[0]
    assert history.count("<past ") == 5  # the reader got the five newest
    with api.db.connect() as conn:
        questions = {str(r["id"]): r["question"] for r in conn.execute("SELECT id, question FROM readings")}
    shown = [questions[e["id"]] for e in body["earlier"]]
    assert shown == ["Question 10?", "Question 20?", "Question 30?"]
    assert all(f"<past_question>{q}</past_question>" in history for q in shown)


def test_a_guest_a_reading_without_topic_and_the_first_one_get_an_empty_block(api):
    past(api, 100, topic="love")
    assert create(api, headers=guest_headers(uuid.uuid4()))["earlier"] == []
    assert create(api, headers=bearer(ANA), topic=None)["earlier"] == []
    assert create(api, headers=bearer(BEN))["earlier"] == []  # nothing earlier on this account


def test_the_note_and_the_outcome_never_reach_the_reader(api):
    past(api, 100, topic="love", note="NOTE-8b2 my secret", outcome="partly")
    body = create(api, headers=bearer(ANA))
    assert body["earlier"][0]["outcome"] == "partly"
    api.client.get(f"/api/readings/{body['id']}/stream", headers=bearer(ANA))
    content = api.reader.stream_calls()[-1]["messages"][0]["content"]
    assert "NOTE-8b2" not in content and "partly" not in content


def test_the_same_request_again_and_the_owners_get_have_the_block(api):
    past(api, 100, topic="love")
    request_id = str(uuid.uuid4())
    first = create(api, headers=bearer(ANA), request_id=request_id)
    again = create(api, headers=bearer(ANA), request_id=request_id)
    assert again["id"] == first["id"] and again["earlier"] == first["earlier"] and len(first["earlier"]) == 1
    owner = api.client.get(f"/api/readings/{first['id']}", headers=bearer(ANA)).json()
    assert owner["earlier"] == first["earlier"]
    shared = api.new_client().get(f"/api/readings/{first['id']}").json()
    assert "earlier" not in shared  # anyone with the link sees the cards, never the owner's diary


def test_a_database_failure_after_the_reading_gives_no_block_not_an_error(api, monkeypatch):
    reading = {"user_id": ANA, "topic": "love", "lang": "en", "id": uuid.uuid4(), "created_at": api.clock()}

    def broken(*args, **kwargs):
        raise flow.DatabaseUnavailable("down")

    monkeypatch.setattr(flow, "earlier_readings", broken)
    assert flow.load_earlier(api.ctx, reading) == []


def test_any_failure_in_the_block_gives_no_block_not_a_500(api, caplog):
    """Review M3: a card id unknown to the deck in an earlier reading (a real path, not a replaced function) must not
    turn the reading just made into a 500; the log names the error type, never the question."""
    past(api, 100, topic="love")
    with api.db.connect() as conn:
        conn.execute("UPDATE readings SET cards = '[{\"card_id\": \"no-such-card\", \"position\": \"past\","
                     " \"reversed\": false}]'::jsonb WHERE question = 'Question 100?'")
    with caplog.at_level("WARNING"):
        body = create(api, headers=bearer(ANA))
    assert body["earlier"] == []
    assert "KeyError" in caplog.text and "Question 100" not in caplog.text and "How can I open up" not in caplog.text



# --- stage 8.3, owner decision 71: a Celtic Cross with a topic has the reader's memory and the block, as any reading ---

def test_a_celtic_cross_with_a_topic_gets_the_history_and_the_earlier_block(api):
    from psycopg.types.json import Jsonb

    from app.draw import draw_spread
    past(api, 100, topic="work")
    cross = past(api, 50, topic="work")
    with api.db.connect() as conn:
        conn.execute("UPDATE readings SET kind = 'celtic_cross', cards = %s WHERE id = %s",
                     (Jsonb(draw_spread("earlier-cross", "celtic_cross", api.ctx.cards.order)), cross["id"]))
    body = create(api, headers=bearer(ANA), kind="celtic_cross", topic="work", question="What do I need to see at work?")
    assert [e["kind"] for e in body["earlier"]] == ["celtic_cross", "three"] and body["topic"] == "work"
    assert len(body["earlier"][0]["cards"]) == 10 and all(c["name"] for c in body["earlier"][0]["cards"])
    api.client.get(f"/api/readings/{body['id']}/stream", headers=bearer(ANA))
    call = api.reader.stream_calls()[-1]
    content = call["messages"][0]["content"]
    assert call["system"] == api.ctx.prompts[("reader.celtic", "en")].text
    assert content.startswith("<history>") and content.count("<past ") == 2 and "<topic>work</topic>" in content
