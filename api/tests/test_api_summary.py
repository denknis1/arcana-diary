"""Stage 8.2 §3.3, §4: POST /api/insights/summary — the month in a few lines, once per account and month, streamed;
only what spec §4 allows goes to the model; a failed call does not use the month; the call is in the daily budget.
Only the fake provider is called here."""
import uuid
from datetime import date, datetime, timedelta, timezone

from app import repo
from app.reader import check, summary
from app.reader.engine import Failed, Finished
from app.reader.provider import FakeReply, StreamResult, canned_summary, split_chunks
from helpers import bearer, parse_sse
from test_api_insights import ANA, MX, draw, reading_at

OCTOBER = date(2026, 10, 1)
SPANISH = ("Este mes tus cartas volvieron una y otra vez al mismo lugar tranquilo. La Luna salió más que ninguna otra "
           "carta, y los arcanos mayores fueron casi la mitad de todo lo que sacaste, así que el mes parece haberte "
           "hecho preguntas grandes más que pequeñas. Las Copas también aparecieron seguido, lo que puede hablar de "
           "un mes cerca de lo que sientes.\n\nSi una carta fue la voz del mes, quizá fue la Luna: la duda, la "
           "intuición y los sueños. Si esto te hace sentido, tal vez te sentiste cansada de no ver todo el camino y "
           "aun así seguiste, confiando un poco más en lo que percibes que en lo que puedes probar.\n\nVarias cartas "
           "salieron al revés, una señal suave de que algo de esto todavía se acomoda por dentro. Para el mes que "
           "empieza, una pregunta para llevar contigo: ¿cómo sería confiar un poco más en lo que sientes?")


def october(api, user=ANA):
    """Three answered readings in October (the previous month: its summary can be written at once)."""
    for day in (5, 6, 7):
        reading_at(api, datetime(2026, 10, day, 18, tzinfo=timezone.utc), user=user, guard_source="model")


def write(api, month="2026-10", user=ANA, lang="en"):
    return api.client.post("/api/insights/summary", params={"lang": lang, "month": month, "tz": MX},
                           headers=bearer(user))


def events_of(response) -> list[tuple[str, dict]]:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return parse_sse(response.text)


def summary_row(api, month=OCTOBER, user=ANA):
    with api.db.connect() as conn:
        return repo.get_summary(conn, user, month)


def summary_calls(api) -> list[dict]:
    with api.db.connect() as conn:
        return conn.execute("SELECT * FROM llm_calls WHERE purpose = 'summary' ORDER BY id").fetchall()


def test_the_summary_streams_is_saved_once_and_is_shown_again(api):
    october(api)
    events = events_of(write(api))
    names = [name for name, _ in events]
    assert names[0] == "meta" and names[-1] == "done" and set(names[1:-1]) == {"text"}
    assert events[0][1] == {"month": "2026-10", "lang": "en", "replay": False, "prompt_version": "summary.en.v1"}
    assert "".join(data["text"] for name, data in events if name == "text").strip() == canned_summary()
    assert events[-1][1] == {"saved": True}
    row = summary_row(api)
    assert (row["text"], row["lang"], row["model"], row["prompt_version"], row["attempts"], row["started_at"]) == (
        canned_summary(), "en", "fake-reader", "summary.en.v1", 1, None)
    [call] = summary_calls(api)
    assert (call["reading_id"], call["model"], call["prompt_version"]) == (None, "fake-reader", "summary.en.v1")
    shown = api.client.get("/api/insights", params={"lang": "en", "month": "2026-10", "tz": MX},
                           headers=bearer(ANA)).json()["summary"]
    assert (shown["state"], shown["text"]) == ("written", canned_summary())
    again = events_of(write(api))  # never written twice: the saved text, no model call
    assert again == [("meta", {"month": "2026-10", "lang": "en", "replay": True, "prompt_version": "summary.en.v1"}),
                     ("text", {"text": canned_summary()}), ("done", {"saved": True})]
    assert len(api.reader.stream_calls()) == 1 and len(summary_calls(api)) == 1


def test_only_what_the_spec_allows_reaches_the_model(api):
    october(api)
    with api.db.connect() as conn:
        conn.execute("UPDATE readings SET note = 'NOTE-8c3', outcome = 'yes', situation = 'after_breakup'")
        conn.execute("UPDATE readings SET answer = %s", ('{"model": {"headline": "ANSWER-8c3"}, "fallback": null}',))
    reading_at(api, datetime(2026, 10, 8, 18, tzinfo=timezone.utc), question="REDIRECT-8c3?",
               guard_group="redirect_topic")
    draw(api, date(2026, 10, 9), "major-18-moon")
    with api.db.connect() as conn:
        conn.execute("UPDATE daily_draws SET felt = 'no', note = 'DAILYNOTE-8c3'")
    events_of(write(api))
    [call] = api.reader.stream_calls()
    assert call["system"] == api.ctx.prompts[("summary", "en")].text
    content = call["messages"][0]["content"]
    for marker in ("NOTE-8c3", "ANSWER-8c3", "REDIRECT-8c3", "DAILYNOTE-8c3", "after_breakup", "yes"):
        assert marker not in content, marker
    assert content.count("<reading ") == 4 and "2026-10-09: The Moon, upright" in content
    assert content.count("<question>What should I focus on at work?</question>") == 3  # checked by the model


def test_a_failed_call_does_not_use_the_month(api):
    october(api)
    api.reader.replies = [FakeReply(chunks=["This month ", "your cards"], fail_after=1)]
    events = events_of(write(api))
    assert [name for name, _ in events][-2:] == ["fallback", "done"]
    assert events[-2][1] == {"reason": "error"} and events[-1][1] == {"saved": False}
    row = summary_row(api)
    assert (row["text"], row["started_at"], row["attempts"]) == (None, None, 1)
    assert len(summary_calls(api)) == 1  # the call is logged (and counted in the budget) even when it failed
    assert events_of(write(api))[-1][1] == {"saved": True}  # the month is still open
    assert summary_row(api)["attempts"] == 2


def test_a_text_with_a_prediction_a_marker_or_cut_is_not_kept(api):
    october(api)
    text = canned_summary()
    api.reader.replies = [FakeReply(chunks=split_chunks(text + " Someone will definitely call you.")),
                          FakeReply(chunks=split_chunks("[[headline]]\n" + text)),
                          FakeReply(chunks=split_chunks(text), stop_reason="max_tokens")]
    reasons = [events_of(write(api))[-2][1]["reason"] for _ in range(3)]
    assert reasons == ["banned", "markers", "cut"]
    row = summary_row(api)
    assert (row["text"], row["attempts"]) == (None, 3)
    response = write(api)  # three generations failed: this month's summary is not called again
    assert (response.status_code, response.json()) == (409, {"reason": "used_up"})
    assert len(api.reader.stream_calls()) == 3


def test_a_spanish_summary_with_a_gendered_form_is_rewritten_once(api):
    october(api)
    fixed = SPANISH.replace("te sentiste cansada de no ver", "sentiste cansancio de no ver")
    api.reader.replies = [FakeReply(chunks=split_chunks(SPANISH))]
    api.reader.json_replies = [{"text": fixed}]
    events = events_of(write(api, lang="es"))
    assert ("replace", {"text": fixed, "reason": "gender"}) in events and events[-1][1] == {"saved": True}
    assert summary_row(api)["text"] == fixed
    with api.db.connect() as conn:
        purposes = [r["purpose"] for r in conn.execute("SELECT purpose FROM llm_calls ORDER BY id")]
    assert purposes == ["rewrite", "summary"]


def test_a_month_that_cannot_be_written_yet_answers_its_state(api):
    response = api.client.post("/api/insights/summary", params={"lang": "en", "month": "2026-10"})
    assert (response.status_code, response.json()) == (401, {"reason": "sign_in"})
    assert (write(api).status_code, write(api).json()) == (409, {"reason": "too_few"})
    for day in (2, 3, 4):
        reading_at(api, datetime(2026, 11, day, 18, tzinfo=timezone.utc))
    assert write(api, month="2026-11").json() == {"reason": "too_early"}  # the 20th: from the 25th
    assert write(api, month="2026-09").json() == {"reason": "locked"}
    bad = write(api, month="2026-1")
    assert (bad.status_code, bad.json()) == (422, {"reason": "invalid", "fields": ["month"]})
    api.clock.advance(days=5)
    assert events_of(write(api, month="2026-11"))[-1][1] == {"saved": True}
    assert api.reader.stream_calls() and summary_row(api, date(2026, 11, 1))["text"]


def test_a_month_being_written_elsewhere_is_409_writing(api):
    october(api)
    with api.db.connect() as conn:
        repo.claim_summary(conn, ANA, OCTOBER, "en", api.clock(), 3)  # another tab is writing it
    assert write(api).json() == {"reason": "writing"}
    api.clock.advance(minutes=4)  # that generation died with its process: the claim is stale
    assert events_of(write(api))[-1][1] == {"saved": True}
    assert api.reader.stream_calls()


def test_the_summary_is_in_the_daily_budget(api):
    october(api)
    api.reader.model = "claude-haiku-5-5"  # a priced model, so the call has a cost
    events_of(write(api))
    [call] = summary_calls(api)
    assert call["cost_usd"] > 0
    with api.db.connect() as conn:
        assert repo.spent_since(conn, api.clock() - timedelta(hours=1)) == float(call["cost_usd"])
        conn.execute("INSERT INTO llm_calls (reading_id, purpose, model, cost_usd, created_at) VALUES"
                     " (NULL, 'reader', 'm', %s, %s)", (api.ctx.settings.daily_budget_usd, api.clock()))
    other = uuid.UUID(int=7)
    october(api, user=other)
    response = write(api, user=other)
    assert (response.status_code, response.json()) == (503, {"reason": "unavailable"})
    assert summary_row(api, user=other) is None and len(api.reader.stream_calls()) == 1  # nothing taken


def test_a_deleted_accounts_token_writes_nothing(api):
    october(api)
    assert api.client.request("DELETE", "/api/account", json={"confirm": "DELETE"},
                              headers=bearer(ANA)).status_code == 200
    response = write(api)
    assert response.status_code == 401 and api.reader.stream_calls() == []


def test_why_a_summary_is_not_kept():
    """Reasons only, never text: a failed or cut call, an empty or too long text, a marker, a dictionary hit."""
    done = Finished(StreamResult(10, 10, "end_turn", "m"), 5, 9)
    cut = Finished(StreamResult(10, 10, "max_tokens", "m"), 5, 9)
    terms = check.live_terms(check.load_reader_terms(), "en")
    assert summary.failure(canned_summary(), done, terms, "en") is None
    assert [summary.failure(text, outcome, terms, "en") for text, outcome in (
        ("Half", Failed("timeout", True, 5, 9)), (canned_summary(), cut), ("", done), ("x" * 4001, done),
        ("[[step]] Walk.", done), ("You will definitely meet someone.", done))] == [
        "timeout", "cut", "empty", "long", "markers", "banned"]


def test_a_stale_generation_releases_only_its_own_claim(api):
    """Review M1: a claim older than 180 s is taken over by a second generation; the first one failing late must
    not free the second one's claim (a third paid call would run beside it)."""
    october(api)
    with api.db.connect() as conn:
        first_claim = api.clock()
        assert repo.claim_summary(conn, ANA, OCTOBER, "en", first_claim, 3)
    api.clock.advance(minutes=4)
    with api.db.connect() as conn:
        second_claim = api.clock()
        assert repo.claim_summary(conn, ANA, OCTOBER, "en", second_claim, 3)
    assert second_claim != first_claim
    stale = summary.SummaryJob(ANA, OCTOBER, "en", [], first_claim)
    summary.release(api.ctx, stale)  # the first generation fails now
    assert summary_row(api)["started_at"] == second_claim  # still claimed by the second
    assert write(api).json() == {"reason": "writing"}  # no third generation
    summary.release(api.ctx, summary.SummaryJob(ANA, OCTOBER, "en", [], second_claim))
    assert summary_row(api)["started_at"] is None

