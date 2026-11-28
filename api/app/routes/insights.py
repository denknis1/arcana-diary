"""The diary's Insights (spec 2026-11-28 stage 8.2 §3), signed in only (401 "sign_in").

- GET /api/insights?lang=&month=YYYY-MM&tz= — "did it come true?" over all time (totals, and per topic from two
  marks), up to five readings waiting for a mark (the diary's free list, older than seven local days, no mark: the
  site marks them with PATCH /api/diary/{id}, the same record as in the diary), the cards of the month (readings and
  cards of the day of the person's local month: the five most frequent, the suits, the reversed ones) and the state
  of the month's summary. The free months are the calendar's: this one and the previous one (stage 8.1); an older
  month answers locked with no cards (kept, for Plus).
- POST /api/insights/summary?lang=&month=&tz= — the month in a few lines by the reader's model, as a stream
  (reader/summary.py).

Both count against the per-address limit of the Card of the Day routes. No mark, note or answer goes to a model
(compose.summary_messages takes only what spec §4 allows); everything shown is text.
"""
from typing import Literal

from fastapi import APIRouter, Query, Request

from app import account_repo, insights, journal, limits, repo
from app.config import FREE_DIARY_VISIBLE, SUMMARY_ATTEMPTS
from app.context import get_ctx
from app.routes.common import respond, sign_in_required, viewer
from app.routes.daily import too_fast
from app.routes.diary import diary_item

router = APIRouter(prefix="/api")


def cards_view(ctx, month: dict, lang: str) -> dict:
    return {**month, "top": [{"card_id": card_id, "name": ctx.cards.name(card_id, lang), "count": count}
                             for card_id, count in month["top"]]}


def summary_view(state: str, first, row: dict | None) -> dict:
    written = state == "written"
    return {"state": state, "opens_on": insights.summary_opens_on(first) if state == "too_early" else None,
            "text": row["text"] if written else None, "lang": row["lang"] if written else None,
            "created_at": row["created_at"] if written else None}


def month_state(ctx, conn, user_id, first, today, zone) -> tuple[list[dict], list[dict], dict | None, str]:
    """The month's readings and cards of the day (what spec §4 allows), its summary row and the summary state."""
    start, end = insights.month_bounds(first, zone)
    readings = repo.month_readings(conn, user_id, start, end)
    draws = repo.month_draws(conn, user_id, first, journal.next_month(first))
    row = repo.get_summary(conn, user_id, first)
    state = insights.summary_state(first, today, len(readings), len(draws), row, ctx.clock(), repo.STREAM_CLAIM_STALE,
                                   SUMMARY_ATTEMPTS)
    return readings, draws, row, state


@router.get("/insights")
def get_insights(request: Request, lang: Literal["en", "es"], month: str | None = Query(default=None, max_length=7),
                 tz: str | None = None):
    ctx = get_ctx(request)
    who = viewer(ctx, request)
    if too_fast(ctx, request, ctx.clock()):
        return respond(429, {"reason": "rate"}, who.new_guest)
    if who.user is None:
        return sign_in_required()  # the site shows a guest an example instead
    zone = limits.resolve_tz(tz)
    today = limits.local_day(zone, ctx.clock())
    first = journal.parse_month(month) if month else today.replace(day=1)
    if first is None:
        return respond(422, {"reason": "invalid", "fields": ["month"]})
    oldest, current = journal.free_months(today)
    locked = first < oldest
    with ctx.db.connect() as conn:
        outcomes = insights.outcome_stats(repo.outcome_counts(conn, who.user.id))
        visible = account_repo.diary_page(conn, who.user.id, None, FREE_DIARY_VISIBLE)
        cards, month_summary = None, summary_view("locked", first, None)
        if not locked:
            readings, draws, row, state = month_state(ctx, conn, who.user.id, first, today, zone)
            cards = cards_view(ctx, insights.month_cards(readings, draws, ctx.cards.deck, ctx.cards.order), lang)
            month_summary = summary_view(state, first, row)
    return respond(200, {
        "today": today.isoformat(), "month": journal.month_key(first),
        "months": [journal.month_key(oldest), journal.month_key(current)], "locked": locked,
        "outcomes": outcomes, "waiting": [diary_item(ctx, row) for row in insights.waiting(visible, today, zone)],
        "cards": cards, "summary": month_summary})
