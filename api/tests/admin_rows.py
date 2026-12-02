"""Stage 8.4: rows for the admin summary tests, written straight into the test database."""
import uuid
from datetime import date, datetime, timezone

from psycopg.types.json import Jsonb

from app import repo
from helpers import make_reading


def at(day: date, hour: int = 12) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)


def llm_call(conn, day: date, cost: float | None = 0.01, purpose: str = "reader", model: str = "claude-haiku-5-5",
             hour: int = 12, tokens=(100, 50), ms=(None, None), refusal: str | None = None) -> None:
    repo.log_llm_call(conn, {"reading_id": None, "purpose": purpose, "model": model, "prompt_version": "v",
                             "ms_first_token": ms[0], "ms_total": ms[1], "tokens_in": tokens[0],
                             "tokens_out": tokens[1], "cost_usd": cost, "stop_reason": "end_turn",
                             "refusal_category": refusal, "created_at": at(day, hour)})


def llm_day(conn, day: date, cost: float, purpose: str = "reader", model: str = "claude-haiku-5-5", calls: int = 1,
            tokens=(100, 50)) -> None:
    conn.execute("INSERT INTO llm_daily (day, purpose, model, calls, tokens_in, tokens_out, cost_usd)"
                 " VALUES (%s, %s, %s, %s, %s, %s, %s)", (day, purpose, model, calls, tokens[0], tokens[1], cost))


def event(conn, day: date, name: str, tool: str | None = None, lang: str = "en", **params) -> None:
    conn.execute("INSERT INTO events (day, name, tool, lang, params, created_at) VALUES (%s, %s, %s, %s, %s, %s)",
                 (day, name, tool, lang, Jsonb(params), at(day)))


def profile(conn, day: date, user_id: uuid.UUID | None = None) -> uuid.UUID:
    user_id = user_id or uuid.uuid4()
    conn.execute("INSERT INTO profiles (user_id, created_at) VALUES (%s, %s)", (user_id, at(day)))
    return user_id


def reading(conn, day: date, user_id=None, lang: str = "en", shown: str | None = "model", hour: int = 12) -> None:
    row = make_reading(now=at(day, hour), user_id=user_id, lang=lang, expires_at=None if user_id else at(day, hour))
    repo.insert_reading(conn, row)
    conn.execute("UPDATE readings SET answer_shown = %s WHERE id = %s", (shown, row["id"]))


def card(conn, day: date, user_id=None, felt: str | None = None) -> None:
    owner = ("user_id", user_id) if user_id else ("guest_id", uuid.uuid4())
    conn.execute(f"INSERT INTO daily_draws ({owner[0]}, day, card_id, reversed, felt) VALUES (%s, %s, %s, false, %s)",
                 (owner[1], day, "major-18-moon", felt))
