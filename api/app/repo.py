"""SQL for readings, follow-ups, the daily card, guard counts and the LLM call log (spec §4.3).

Every function takes a connection from Database.connect(); the caller owns the transaction.
"""
from datetime import timedelta

from psycopg.types.json import Jsonb

STREAM_CLAIM_STALE = timedelta(seconds=180)
EMPTY_ANSWER = {"model": None, "fallback": None}


def insert_reading(conn, reading: dict) -> bool:
    """user_id: the account of a signed-in person (spec 4.3 §5); without it the reading is a guest's.
    guard_source: GuardResult.source of the question check (migration 003); None without a question.
    request_id: the site's request number (migration 005), or None. False when the owner already has a reading
    with this request_id (a parallel repeat of the same request won): nothing is inserted."""
    row = conn.execute(
        "INSERT INTO readings (id, guest_id, user_id, lang, kind, question, topic, situation, source_card_id, cards,"
        " seed, verdict, guard_group, guard_source, request_id, created_at, expires_at)"
        " VALUES (%(id)s, %(guest_id)s, %(user_id)s, %(lang)s, %(kind)s, %(question)s, %(topic)s, %(situation)s,"
        " %(source_card_id)s, %(cards)s, %(seed)s, %(verdict)s, %(guard_group)s, %(guard_source)s, %(request_id)s,"
        " %(created_at)s, %(expires_at)s) ON CONFLICT DO NOTHING RETURNING id",
        {"user_id": None, "guard_source": None, "request_id": None, **reading,
         "cards": Jsonb(reading["cards"])}).fetchone()
    return row is not None


def find_reading_by_request(conn, request_id, user_id, guest_id, now) -> dict | None:
    """Spec 4.5 §5: the reading its owner already made with this request number — the account's when signed in,
    otherwise the device's guest reading (stage 4.3 §6); another owner's number finds nothing, nor does an expired
    reading."""
    if user_id is not None:
        owner, args = "user_id = %s", (request_id, user_id, now)
    else:
        owner, args = "user_id IS NULL AND guest_id = %s", (request_id, guest_id, now)
    return conn.execute(f"SELECT * FROM readings WHERE request_id = %s AND {owner}"
                        " AND (expires_at IS NULL OR expires_at > %s)", args).fetchone()


def get_reading(conn, reading_id, now) -> dict | None:
    return conn.execute("SELECT * FROM readings WHERE id = %s AND (expires_at IS NULL OR expires_at > %s)",
                        (reading_id, now)).fetchone()


def claim_stream(conn, reading_id, now) -> bool:
    """One generation writes a reading; a claim older than STREAM_CLAIM_STALE is free again (a crashed process)."""
    row = conn.execute(
        "UPDATE readings SET stream_started_at = %s WHERE id = %s AND answer IS NULL"
        " AND (stream_started_at IS NULL OR stream_started_at < %s) RETURNING id",
        (now, reading_id, now - STREAM_CLAIM_STALE)).fetchone()
    return row is not None


def release_stream(conn, reading_id) -> None:
    """м-н8: a generation stopped by the database frees its claim at once, not after STREAM_CLAIM_STALE."""
    conn.execute("UPDATE readings SET stream_started_at = NULL WHERE id = %s AND answer IS NULL", (reading_id,))


def save_answer(conn, reading_id, answer: dict, shown: str, model: str | None, prompt_version: str) -> None:
    conn.execute("UPDATE readings SET answer = %s, answer_shown = %s, model = %s, prompt_version = %s,"
                 " stream_started_at = NULL WHERE id = %s",
                 (Jsonb(answer), shown, model, prompt_version, reading_id))


def save_crisis(conn, reading_id, model: str | None, prompt_version: str) -> None:
    """The reader saw signs of crisis (§8.6): keep only the mark and the language, drop the question (§3.4)."""
    conn.execute("UPDATE readings SET question = NULL, topic = NULL, situation = NULL, answer = %s,"
                 " answer_shown = 'crisis', model = %s, prompt_version = %s, stream_started_at = NULL WHERE id = %s",
                 (Jsonb(EMPTY_ANSWER), model, prompt_version, reading_id))


HISTORY_FIELDS = "created_at, question, answer, answer_shown"  # what the reader may see (stage 4.3 §7)
EARLIER_FIELDS = "id, created_at, kind, cards, outcome"  # the site's "Earlier on this topic" (stage 8.2 §2)


def topic_history(conn, user_id, topic: str, before, exclude_id, limit: int,
                  fields: str = HISTORY_FIELDS) -> list[dict]:
    """Stage 4.3 §7: the account's latest earlier answered readings on the same topic, oldest first. For the reader
    only what it may see is selected (HISTORY_FIELDS) — the time, the question and the stored answer (for its
    headline); never the note or the outcome. Stage 8.2 §2: the block "Earlier on this topic" under the answer is the
    same selection with EARLIER_FIELDS (the outcome included: it is shown to the owner, never sent to a model), so it
    shows exactly what the reader could take into account.
    A crisis answer has no topic (save_crisis), so it never matches. Only guard_group 'ok': a question the check
    redirected (health, safety, another person, money) must not come back by name in a later reading, where the rule
    "do not name what you decline" no longer knows about it. And only a question the check really classified
    (guard_source 'terms' or 'model'): a timeout or an error also gives 'ok' (fail open), and a row from before
    migration 003 has no source — neither is a checked 'ok' (final review I2). A reading without a question has
    nothing to check and stays in."""
    rows = conn.execute(
        f"SELECT {fields} FROM readings WHERE user_id = %s AND topic = %s"
        " AND id <> %s AND created_at < %s AND answer_shown IN ('model', 'fallback') AND guard_group = 'ok'"
        " AND (question IS NULL OR guard_source IN ('terms', 'model'))"
        " ORDER BY created_at DESC LIMIT %s", (user_id, topic, exclude_id, before, limit)).fetchall()
    return rows[::-1]


def reset_for_retry(conn, reading_id, retry_limit: int) -> int | None:
    """Only a fallback answer with retries left is reset; None — someone else got there first or no retries."""
    row = conn.execute("UPDATE readings SET answer = NULL, answer_shown = NULL, stream_started_at = NULL,"
                       " retries = retries + 1 WHERE id = %s AND answer_shown = 'fallback' AND retries < %s"
                       " RETURNING retries", (reading_id, retry_limit)).fetchone()
    return row["retries"] if row else None


def list_followups(conn, reading_id) -> list[dict]:
    return conn.execute("SELECT * FROM followups WHERE reading_id = %s ORDER BY n", (reading_id,)).fetchall()


def insert_followup(conn, followup: dict) -> bool:
    """False when the reading already has a follow-up with this n or this request_id (migration 005)."""
    row = conn.execute("INSERT INTO followups (id, reading_id, n, question, guard_group, paid_day, request_id,"
                       " created_at) VALUES (%(id)s, %(reading_id)s, %(n)s, %(question)s, %(guard_group)s,"
                       " %(paid_day)s, %(request_id)s, %(created_at)s) ON CONFLICT DO NOTHING RETURNING id",
                       {"guard_group": "ok", "paid_day": None, "request_id": None, **followup}).fetchone()
    return row is not None


def save_followup_answer(conn, followup_id, answer: dict, model: str | None, counted: bool = True) -> bool:
    """counted=False: a cut or replaced answer, kept with both texts, does not use a free follow-up (§9.4).

    False when the row is gone (freed as stale while its generation was still running): nothing is saved.
    """
    row = conn.execute("UPDATE followups SET answer = %s, model = %s, counted = %s WHERE id = %s RETURNING id",
                       (Jsonb(answer), model, counted, followup_id)).fetchone()
    return row is not None


def tombstone_followup(conn, followup_id) -> bool:
    """Stage 4.5 review I1: the reader's own [[crisis]] keeps the row as a mark — answer {"crisis": true}, not
    counted, the question blanked (never stored) — so the same request_id again shows the crisis help instead of
    asking the model again. False when the row is gone (freed as stale)."""
    row = conn.execute("UPDATE followups SET answer = %s, question = '', counted = false WHERE id = %s RETURNING id",
                       (Jsonb({"crisis": True}), followup_id)).fetchone()
    return row is not None


def delete_old_tombstones(conn, before) -> int:
    """Owner decision 22.11.2026: a follow-up crisis tombstone is only needed for the repeat window; the hourly
    cleanup deletes the ones made before `before` (a day ago). Its attempt stays counted (n is the counter)."""
    return conn.execute("DELETE FROM followups WHERE answer = %s AND created_at < %s",
                        (Jsonb({"crisis": True}), before)).rowcount


def delete_followup(conn, followup_id) -> bool:
    """True when this call deleted the row; False when it was already gone (so nobody refunds twice)."""
    row = conn.execute("DELETE FROM followups WHERE id = %s RETURNING id", (followup_id,)).fetchone()
    return row is not None


def delete_stale_followups(conn, reading_id, before) -> list:
    """A follow-up still without an answer after STREAM_CLAIM_STALE was cut by a crash: free its slot.

    Returns paid_day of every deleted row (None for a free one), so the caller gives paid readings back (§10.1).
    """
    rows = conn.execute("DELETE FROM followups WHERE reading_id = %s AND answer IS NULL AND created_at < %s"
                        " RETURNING paid_day", (reading_id, before)).fetchall()
    return [r["paid_day"] for r in rows]


def delete_all_stale_followups(conn, before) -> list[dict]:
    """Housekeeping: every unanswered follow-up older than `before` (cut by a restart), across readings.

    Returns guest_id, user_id and paid_day per deleted row; RETURNING hands each paid row to exactly one caller.
    """
    return conn.execute("DELETE FROM followups f USING readings r WHERE r.id = f.reading_id"
                        " AND f.answer IS NULL AND f.created_at < %s RETURNING r.guest_id, r.user_id, f.paid_day",
                        (before,)).fetchall()


def get_daily_cache(conn, card_id: str, reversed_: bool, lang: str, day) -> dict | None:
    return conn.execute("SELECT * FROM daily_cache WHERE card_id = %s AND reversed = %s AND lang = %s AND day = %s",
                        (card_id, reversed_, lang, day)).fetchone()


def put_daily_cache(conn, row: dict) -> None:
    conn.execute("INSERT INTO daily_cache (card_id, reversed, lang, day, text, model, prompt_version)"
                 " VALUES (%(card_id)s, %(reversed)s, %(lang)s, %(day)s, %(text)s, %(model)s, %(prompt_version)s)"
                 " ON CONFLICT (card_id, reversed, lang, day) DO NOTHING", row)


def cached_daily_keys(conn, day) -> set[tuple[str, bool, str]]:
    rows = conn.execute("SELECT card_id, reversed, lang FROM daily_cache WHERE day = %s", (day,)).fetchall()
    return {(r["card_id"], r["reversed"], r["lang"]) for r in rows}


def record_daily_draw(conn, guest_id, day, card_id: str, reversed_: bool) -> None:
    conn.execute("INSERT INTO daily_draws (guest_id, day, card_id, reversed) VALUES (%s, %s, %s, %s)"
                 " ON CONFLICT (guest_id, day) DO NOTHING", (guest_id, day, card_id, reversed_))


DAILY_FIELDS = "day, card_id, reversed, felt, note, noted_at"


def _daily_owner(user_id, guest_id) -> tuple[str, tuple]:
    """Migration 009: a row belongs to an account (user_id) or to a guest cookie (guest_id), never both."""
    return ("user_id = %s", (user_id,)) if user_id is not None else ("guest_id = %s", (guest_id,))


def account_daily_draw(conn, user_id, day, card_id: str, reversed_: bool) -> dict:
    """Stage 8.1 §3: one card per account and day on every device. The first request of the day stores `card_id`;
    every later one is ignored: the account's card stays, also when this device's guest card of the same day is
    claimed (the claim deletes the device's card, see account_repo.claim_daily)."""
    conn.execute("INSERT INTO daily_draws (user_id, day, card_id, reversed) VALUES (%s, %s, %s, %s)"
                 " ON CONFLICT (user_id, day) DO NOTHING", (user_id, day, card_id, reversed_))
    return conn.execute(f"SELECT {DAILY_FIELDS} FROM daily_draws WHERE user_id = %s AND day = %s",
                        (user_id, day)).fetchone()


def draw_days(conn, user_id, guest_id) -> list:
    """Every day with a card of this owner, oldest first (the streaks)."""
    where, args = _daily_owner(user_id, guest_id)
    return [r["day"] for r in conn.execute(f"SELECT day FROM daily_draws WHERE {where} ORDER BY day", args)]


def calendar_rows(conn, user_id, guest_id, start, end, lang: str) -> list[dict]:
    """The owner's cards from `start` to before `end`, oldest first, each with the text the daily job cached for
    it in `lang` (cached_text, None once the cache is gone: the caller then uses the card base)."""
    where, args = _daily_owner(user_id, guest_id)
    return conn.execute(
        f"SELECT d.day, d.card_id, d.reversed, d.felt, d.note, d.noted_at, c.text AS cached_text FROM daily_draws d"
        " LEFT JOIN daily_cache c ON c.card_id = d.card_id AND c.reversed = d.reversed AND c.day = d.day"
        f" AND c.lang = %s WHERE d.{where} AND d.day >= %s AND d.day < %s ORDER BY d.day",
        (lang, *args, start, end)).fetchall()


def set_daily_mark(conn, user_id, day, fields: dict, now) -> dict | None:
    """Stage 8.1 §3: only the fields present in `fields` ("felt", "note") change; noted_at is `now`, or NULL once
    both are empty. None when the account has no card that day (a card is never drawn after the fact)."""
    row = conn.execute("SELECT felt, note FROM daily_draws WHERE user_id = %s AND day = %s FOR UPDATE",
                       (user_id, day)).fetchone()
    if row is None:
        return None
    if not fields:
        return conn.execute(f"SELECT {DAILY_FIELDS} FROM daily_draws WHERE user_id = %s AND day = %s",
                            (user_id, day)).fetchone()
    felt = fields["felt"] if "felt" in fields else row["felt"]
    note = fields["note"] if "note" in fields else row["note"]
    noted_at = None if felt is None and note is None else now
    return conn.execute(f"UPDATE daily_draws SET felt = %s, note = %s, noted_at = %s WHERE user_id = %s AND day = %s"
                        f" RETURNING {DAILY_FIELDS}", (felt, note, noted_at, user_id, day)).fetchone()


def upsert_push(conn, sub: dict) -> bool:
    """Stage 8.1: one row per browser endpoint; the same browser subscribing again (another hour, a refresh, another
    owner on a shared computer) replaces its row and clears its failures. last_sent_day stays: at most one a day.
    A guest cannot take a row that belongs to an account: False, nothing changed."""
    return conn.execute(
        "INSERT INTO push_subscriptions (user_id, guest_id, endpoint, p256dh, auth, lang, tz, hour, created_at,"
        " active_at) VALUES (%(user_id)s, %(guest_id)s, %(endpoint)s, %(p256dh)s, %(auth)s, %(lang)s, %(tz)s,"
        " %(hour)s, %(now)s, %(now)s) ON CONFLICT (endpoint) DO UPDATE SET user_id = EXCLUDED.user_id,"
        " guest_id = EXCLUDED.guest_id, p256dh = EXCLUDED.p256dh, auth = EXCLUDED.auth, lang = EXCLUDED.lang,"
        " tz = EXCLUDED.tz, hour = EXCLUDED.hour, fails = 0, active_at = EXCLUDED.active_at"
        " WHERE push_subscriptions.user_id IS NULL OR EXCLUDED.user_id IS NOT NULL RETURNING id", sub).fetchone() \
        is not None


def refresh_push(conn, sub: dict) -> str:
    """The site's daily refresh: update the row of this endpoint, never create one. 'ok'; 'owned' — the row belongs
    to an account and the caller is a guest; 'missing' — no row (deleted account, expired, turned off elsewhere)."""
    updated = conn.execute(
        "UPDATE push_subscriptions SET user_id = %(user_id)s, guest_id = %(guest_id)s, p256dh = %(p256dh)s,"
        " auth = %(auth)s, lang = %(lang)s, tz = %(tz)s, hour = %(hour)s, fails = 0, active_at = %(now)s"
        " WHERE endpoint = %(endpoint)s AND (user_id IS NULL OR %(user_id)s::uuid IS NOT NULL) RETURNING id", sub).fetchone()
    if updated is not None:
        return "ok"
    exists = conn.execute("SELECT 1 FROM push_subscriptions WHERE endpoint = %s", (sub["endpoint"],)).fetchone()
    return "owned" if exists else "missing"


def count_push(conn, user_id, guest_id, endpoint: str) -> int:
    """The owner's other subscriptions (the browser asking now is not counted twice)."""
    where, args = _daily_owner(user_id, guest_id)
    return conn.execute(f"SELECT count(*) AS n FROM push_subscriptions WHERE {where} AND endpoint <> %s",
                        (*args, endpoint)).fetchone()["n"]


def delete_push(conn, endpoint: str, user_id=None) -> bool:
    """A row of an account goes only for that account (user_id); a guest row for whoever knows the endpoint."""
    return conn.execute("DELETE FROM push_subscriptions WHERE endpoint = %s AND (user_id IS NULL OR user_id = %s)"
                        " RETURNING id", (endpoint, user_id)).fetchone() is not None


def push_subscriptions(conn) -> list[dict]:
    """Every subscription; the reminder job picks the due ones by their own zone and hour."""
    return conn.execute("SELECT id, user_id, guest_id, endpoint, p256dh, auth, lang, tz, hour, last_sent_day"
                        " FROM push_subscriptions ORDER BY created_at").fetchall()


def claim_push_day(conn, sub_id, day) -> bool:
    """At most one reminder a day: the first run that marks the day sends; a parallel or repeated run finds it
    marked. False when the day is already marked or the row is gone."""
    return conn.execute("UPDATE push_subscriptions SET last_sent_day = %s WHERE id = %s"
                        " AND last_sent_day IS DISTINCT FROM %s RETURNING id", (day, sub_id, day)).fetchone() \
        is not None


def opened_daily(conn, user_id, guest_id, day) -> bool:
    where, args = _daily_owner(user_id, guest_id)
    return conn.execute(f"SELECT 1 FROM daily_draws WHERE {where} AND day = %s", (*args, day)).fetchone() is not None


def push_delivered(conn, sub_id) -> None:
    conn.execute("UPDATE push_subscriptions SET fails = 0 WHERE id = %s", (sub_id,))


def push_failed(conn, sub_id) -> int | None:
    """One more failed delivery in a row; the new count, None when the row is gone."""
    row = conn.execute("UPDATE push_subscriptions SET fails = fails + 1 WHERE id = %s RETURNING fails",
                       (sub_id,)).fetchone()
    return row["fails"] if row else None


def delete_push_by_id(conn, sub_id) -> None:
    conn.execute("DELETE FROM push_subscriptions WHERE id = %s", (sub_id,))


def touch_guest_push(conn, guest_id, now) -> None:
    """A guest's reminder lives 90 days from the last Card of the Day visit (housekeeping)."""
    conn.execute("UPDATE push_subscriptions SET active_at = %s WHERE guest_id = %s", (now, guest_id))


def outcome_counts(conn, user_id) -> list[dict]:
    """Stage 8.2 §3.1: the account's marked readings over all time, counted per topic and outcome."""
    return conn.execute("SELECT topic, outcome, count(*) AS n FROM readings WHERE user_id = %s AND outcome IS NOT NULL"
                        " GROUP BY topic, outcome ORDER BY topic, outcome", (user_id,)).fetchall()


# Stage 8.2 §4: what a month's reading may give the Insights and the summary — never the note, the outcome, the
# answer or the situation (they are not even selected); compose.summary_messages decides what goes on to the model
MONTH_READING_FIELDS = "created_at, kind, topic, question, cards, verdict, guard_group, guard_source"


def month_readings(conn, user_id, start, end) -> list[dict]:
    """The account's answered readings made from `start` to before `end` (moments), oldest first; a crisis answer
    and a reading without an answer are left out."""
    return conn.execute(f"SELECT {MONTH_READING_FIELDS} FROM readings WHERE user_id = %s AND created_at >= %s"
                        " AND created_at < %s AND answer_shown IN ('model', 'fallback') ORDER BY created_at, id",
                        (user_id, start, end)).fetchall()


def month_draws(conn, user_id, first, next_first) -> list[dict]:
    """The account's cards of the day from `first` to before `next_first` (local days): the card only — never the
    evening mark or the note."""
    return conn.execute("SELECT day, card_id, reversed FROM daily_draws WHERE user_id = %s AND day >= %s AND day < %s"
                        " ORDER BY day", (user_id, first, next_first)).fetchall()


def get_summary(conn, user_id, month) -> dict | None:
    return conn.execute("SELECT lang, text, model, prompt_version, attempts, started_at, created_at"
                        " FROM month_summaries WHERE user_id = %s AND month = %s", (user_id, month)).fetchone()


def claim_summary(conn, user_id, month, lang: str, now, max_attempts: int) -> bool:
    """Stage 8.2 §3.3: one generation of a month's summary at a time, and at most `max_attempts` per month. The
    first claim makes the row; a later one takes it only while it has no text, nobody is writing (or the claim is
    older than STREAM_CLAIM_STALE: a crashed process) and attempts are left. Two parallel claims meet on the
    primary key: the second waits for the first and then finds the row taken. False — not claimed. A claim is
    its `now` (the row's started_at): only the generation that made it may release it (release_summary)."""
    row = conn.execute(
        "INSERT INTO month_summaries (user_id, month, lang, attempts, started_at) VALUES (%s, %s, %s, 1, %s)"
        " ON CONFLICT (user_id, month) DO UPDATE SET lang = EXCLUDED.lang, started_at = EXCLUDED.started_at,"
        " attempts = month_summaries.attempts + 1 WHERE month_summaries.text IS NULL"
        " AND (month_summaries.started_at IS NULL OR month_summaries.started_at < %s)"
        " AND month_summaries.attempts < %s RETURNING attempts",
        (user_id, month, lang, now, now - STREAM_CLAIM_STALE, max_attempts)).fetchone()
    return row is not None


def save_summary(conn, user_id, month, text: str, model: str, prompt_version: str, now) -> bool:
    """The checked text, once. False when the row is gone (the account was deleted meanwhile) or already written."""
    return conn.execute("UPDATE month_summaries SET text = %s, model = %s, prompt_version = %s, created_at = %s,"
                        " started_at = NULL WHERE user_id = %s AND month = %s AND text IS NULL RETURNING month",
                        (text, model, prompt_version, now, user_id, month)).fetchone() is not None


def release_summary(conn, user_id, month, claim, give_back: bool = False) -> int | None:
    """A failed generation frees the month at once. Only its own claim: if a stale claim was taken over by a second
    generation, the first one's late failure leaves it alone. `give_back`: the attempt did not reach the model (or the
    text could not be saved), so it is not counted (never below 0; the same statement that clears the claim). The
    attempts now, or None when the claim was not the caller's."""
    row = conn.execute("UPDATE month_summaries SET started_at = NULL,"
                       " attempts = CASE WHEN %s THEN GREATEST(attempts - 1, 0) ELSE attempts END"
                       " WHERE user_id = %s AND month = %s AND text IS NULL AND started_at = %s RETURNING attempts",
                       (give_back, user_id, month, claim)).fetchone()
    return row["attempts"] if row else None


def count_guard_event(conn, day, lang: str, group: str, source: str) -> None:
    conn.execute("INSERT INTO guard_events (day, lang, guard_group, source, count) VALUES (%s, %s, %s, %s, 1)"
                 " ON CONFLICT (day, lang, guard_group, source) DO UPDATE SET count = guard_events.count + 1",
                 (day, lang, group, source))


def log_llm_call(conn, call: dict) -> None:
    conn.execute("INSERT INTO llm_calls (reading_id, purpose, model, prompt_version, ms_first_token, ms_total,"
                 " tokens_in, tokens_out, cost_usd, stop_reason, refusal_category, created_at)"
                 " VALUES (%(reading_id)s, %(purpose)s, %(model)s, %(prompt_version)s, %(ms_first_token)s,"
                 " %(ms_total)s, %(tokens_in)s, %(tokens_out)s, %(cost_usd)s, %(stop_reason)s,"
                 " %(refusal_category)s, %(created_at)s)", call)


def spent_since(conn, since, purpose: str | None = None) -> float:
    """Model spend in USD since a moment: all calls (DAILY_BUDGET_USD, §8.4) or one purpose ("guard":
    GUARD_BUDGET_USD, §9.2); calls without a price count as 0."""
    row = conn.execute("SELECT coalesce(sum(cost_usd), 0) AS usd FROM llm_calls WHERE created_at >= %s"
                       " AND (%s::text IS NULL OR purpose = %s)", (since, purpose, purpose)).fetchone()
    return float(row["usd"])
