"""The owner's admin page (spec 2026-12-01 stage 8.4 §3, §4): closed API methods for the accounts of ADMIN_USER_IDS.

Everyone else — no token, a bad or expired token, an anonymous session, another account, or the admin off (the list
empty) — gets exactly what an unknown /api/ address gets: 404 {"detail": "Not Found"} (FastAPI's own answer). Never
401 or 403, and nothing is read from the query or the body before the check, so a 422 cannot give the address away
either. That is why this router is registered without check_token (app/main.py): check_token answers 401 for a bad
token. The answers carry Cache-Control: no-store like every /api/* answer (main.ApiHeaders).

- GET /api/admin/summary?period=today|7d|30d|month|prev_month&lang=all|en|es — every block of the page (§2) in one
  answer (admin/queries.py); another value is 422 with its field, after the check.
- GET /api/admin/costs — the fixed costs and the monthly AI budget (admin/costs.py).
- PUT /api/admin/costs — the same body replaces everything in one transaction; a broken rule is 422 with its fields.
"""
import json
import logging
from datetime import timezone

import anyio.from_thread
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import auth
from app.admin import costs, queries
from app.admin.periods import DEFAULT_LANG, DEFAULT_PERIOD, LANGS, PERIODS, spans
from app.auth import AuthError, AuthUnavailable, User
from app.context import get_ctx
from app.routes.common import respond

router = APIRouter(prefix="/api/admin")
log = logging.getLogger("arcana.admin")
OTHER_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


def hidden() -> JSONResponse:
    """The body and status of an unknown /api/ address."""
    return JSONResponse(status_code=404, content={"detail": "Not Found"})


def admin_user(ctx, request: Request) -> User | None:
    """The signed-in account when it is on ADMIN_USER_IDS; None for anyone else, whatever the reason."""
    if not ctx.settings.admin_user_ids:
        return None
    try:
        user = auth.current_user(ctx.auth, request)
    except (AuthError, AuthUnavailable):
        return None
    return user if user is not None and user.id in ctx.settings.admin_user_ids else None


@router.get("/summary")
def get_summary(request: Request):
    ctx = get_ctx(request)
    if admin_user(ctx, request) is None:
        return hidden()
    period = request.query_params.get("period", DEFAULT_PERIOD)
    lang = request.query_params.get("lang", DEFAULT_LANG)
    bad = [name for name, value, allowed in (("period", period, PERIODS), ("lang", lang, LANGS)) if value not in allowed]
    if bad:
        return respond(422, {"reason": "invalid", "fields": bad})
    clock_now = ctx.clock()
    today = clock_now.astimezone(timezone.utc).date()
    now, prev = spans(period, today)
    with ctx.db.connect() as conn:
        items, budget = costs.load_costs(conn)
        money = queries.money(conn, now, prev, today, clock_now, ctx.settings.daily_budget_usd, items, budget)
        tally_now, tally_prev = queries.event_tally(conn, now, lang), queries.event_tally(conn, prev, lang)
        all_now, all_prev = queries.event_tally(conn, now, "all"), queries.event_tally(conn, prev, "all")
        act_now, act_prev = queries.activity(conn, now), queries.activity(conn, prev)
        body = {
            "period": {"key": period, "lang": lang, "today": today.isoformat(), "now": now.as_json(),
                       "prev": prev.as_json()},
            "cloudflare_url": ctx.settings.admin_cloudflare_url or None,
            "tiles": queries.tiles(conn, now, prev, act_now, act_prev, tally_now, tally_prev, all_now, all_prev, money),
            "money": money,
            "funnel": queries.funnel(tally_now, tally_prev),
            "retention": queries.retention(conn, now, prev, today, act_now, act_prev, tally_now, tally_prev, all_now,
                                           all_prev),
            "plus": queries.plus(conn, now, prev, lang, tally_now, tally_prev),
            "quality": queries.quality(conn, now, prev, lang),
        }
    return respond(200, body)


@router.get("/costs")
def get_costs(request: Request):
    ctx = get_ctx(request)
    if admin_user(ctx, request) is None:
        return hidden()
    with ctx.db.connect() as conn:
        items, budget = costs.load_costs(conn)
    return respond(200, costs.as_json(items, budget))


@router.put("/costs")
def put_costs(request: Request):  # a plain def: the sign-in key fetch and the DB write run in the threadpool
    ctx = get_ctx(request)
    if admin_user(ctx, request) is None:
        return hidden()
    try:
        items, budget = costs.parse_costs(json.loads(anyio.from_thread.run(request.body)))
    except ValueError as exc:  # bad JSON (JSONDecodeError) or a broken rule (CostsInvalid)
        fields = exc.fields if isinstance(exc, costs.CostsInvalid) else ["body"]
        return respond(422, {"reason": "invalid", "fields": fields})
    with ctx.db.connect() as conn:
        costs.save_costs(conn, items, budget)
    log.info("admin: fixed costs saved, %d items", len(items))
    return respond(200, costs.as_json(items, budget))


# Last: any other method or address under /api/admin answers as an unknown address too (no 405 that would show
# that /api/admin/costs exists).
@router.api_route("", methods=OTHER_METHODS, include_in_schema=False)  # /api/admin itself: no 307 to the slash form
@router.api_route("/{rest:path}", methods=OTHER_METHODS, include_in_schema=False)
def anything_else(rest: str = ""):
    return hidden()
