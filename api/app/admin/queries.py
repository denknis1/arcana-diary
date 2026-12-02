"""Stage 8.4 §2: the admin summary, one function per block — aggregates only. No query here returns an e-mail, an
account or device id, a text or a push address; the summary's key whitelist test (test_api_admin_summary.py) holds
the route to that.

Every count comes as a pair {"now": …, "prev": …}: the period and the one it is compared with (admin/periods.py).
The language filter (`lang`: all, en, es) applies to the data that has a language (spec §2): readings shown, the
funnel, Plus, month summaries, "did it come true?" answers, redirects and the fallback share; not to money, accounts,
retention, the Card of the Day, reminders and the model's timings.

Money and readings by day (spec §5.2): a finished day comes from its daily total (llm_daily, readings_daily); a day
without one — today always, yesterday until the hourly rollup has run — is counted live from llm_calls / readings.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal

from app import repo
from app.admin.costs import CostItem, item_cost
from app.admin.periods import Span, month_days
from app.reader.flow import day_start

PURPOSES = ("reader", "followup", "daily", "guard", "rewrite", "summary")
FORECAST_DAYS = 7  # spec §2.2: the average of the last 7 finished days


def pair(now, prev) -> dict:
    return {"now": now, "prev": prev}


def usd(amount) -> float:
    """Dollars as the page gets them: six decimals, as llm_calls keeps them (a cent rounds a cheap call away)."""
    return round(float(amount), 6)


# --- money (§2.1, §2.2) ---

LLM_DAYS = """
WITH rolled AS (
    SELECT day, purpose, model, calls, tokens_in, tokens_out, cost_usd FROM llm_daily
    WHERE day BETWEEN %(start)s AND %(end)s),
live AS (
    SELECT (created_at AT TIME ZONE 'UTC')::date AS day, purpose, model, count(*)::int AS calls,
           coalesce(sum(tokens_in), 0)::bigint AS tokens_in, coalesce(sum(tokens_out), 0)::bigint AS tokens_out,
           coalesce(sum(cost_usd), 0) AS cost_usd
    FROM llm_calls WHERE created_at >= %(since)s AND created_at < %(until)s GROUP BY 1, 2, 3)
SELECT * FROM rolled
UNION ALL
SELECT * FROM live WHERE day NOT IN (SELECT day FROM rolled)
"""


def llm_rows(conn, span: Span) -> list[dict]:
    """Model calls of the span by day, purpose and model: {day, purpose, model, calls, tokens_in, tokens_out,
    cost_usd}."""
    since, until = span.bounds()
    return conn.execute(LLM_DAYS, {"start": span.start, "end": span.end, "since": since, "until": until}).fetchall()


def ai_usd(rows: list[dict]) -> Decimal:
    return sum((Decimal(r["cost_usd"]) for r in rows), Decimal(0))


def by_day(rows: list[dict], span: Span) -> list[dict]:
    """One bar a day of the span, split by purpose (every purpose present, 0 when none)."""
    days = {day: {p: Decimal(0) for p in PURPOSES} for day in span.dates()}
    for r in rows:
        if r["day"] in days and r["purpose"] in days[r["day"]]:
            days[r["day"]][r["purpose"]] += Decimal(r["cost_usd"])
    return [{"day": day.isoformat(), **{p: usd(v) for p, v in parts.items()}, "total": usd(sum(parts.values()))}
            for day, parts in days.items()]


def by_model(rows: list[dict]) -> list[dict]:
    """The models table: calls, tokens in/out, dollars and the average call; the most expensive first."""
    models: dict[str, dict] = {}
    for r in rows:
        m = models.setdefault(r["model"], {"calls": 0, "tokens_in": 0, "tokens_out": 0, "usd": Decimal(0)})
        m["calls"] += r["calls"]
        m["tokens_in"] += r["tokens_in"]
        m["tokens_out"] += r["tokens_out"]
        m["usd"] += Decimal(r["cost_usd"])
    table = [{"model": name, "calls": m["calls"], "tokens_in": m["tokens_in"], "tokens_out": m["tokens_out"],
              "usd": usd(m["usd"]), "usd_per_call": usd(m["usd"] / m["calls"]) if m["calls"] else None}
             for name, m in models.items()]
    return sorted(table, key=lambda m: (-m["usd"], m["model"]))


def forecast(conn, today: date, budget: Decimal | None) -> dict:
    """§2.2: spent since the 1st (today included) + the average of the last 7 finished days × the days left after
    today; with the owner's monthly AI budget when there is one."""
    month_spent = ai_usd(llm_rows(conn, Span(today.replace(day=1), today)))
    last = ai_usd(llm_rows(conn, Span(today - timedelta(days=FORECAST_DAYS), today - timedelta(days=1))))
    average = last / FORECAST_DAYS
    days_left = month_days(today) - today.day
    return {"month_spent_usd": usd(month_spent), "avg_day_usd": usd(average), "days_left": days_left,
            "forecast_usd": usd(month_spent + average * days_left),
            "budget_usd": float(budget) if budget is not None else None}


def fixed(items: list[CostItem], now: Span, prev: Span) -> dict:
    return {"items": [{"name": i.name, "usd_month": float(i.usd_month), "from": i.from_day.isoformat(),
                       "to": i.to_day.isoformat() if i.to_day else None,
                       "usd_period": pair(usd(item_cost(i, now)), usd(item_cost(i, prev)))} for i in items],
            "total_usd": pair(usd(sum((item_cost(i, now) for i in items), Decimal(0))),
                              usd(sum((item_cost(i, prev) for i in items), Decimal(0))))}


def money(conn, now: Span, prev: Span, today: date, clock_now: datetime, limit_usd: float,
          items: list[CostItem], budget: Decimal | None) -> dict:
    rows = llm_rows(conn, now)
    return {"ai_usd": pair(usd(ai_usd(rows)), usd(ai_usd(llm_rows(conn, prev)))),
            "by_day": by_day(rows, now), "by_model": by_model(rows),
            "today": {"spent_usd": usd(repo.spent_since(conn, day_start(clock_now))), "limit_usd": limit_usd},
            "forecast": forecast(conn, today, budget), "fixed": fixed(items, now, prev)}


# --- events (§2.1, §2.3, §2.5) ---

FUNNEL = ("tool_view", "draw_click", "cards_revealed", "reading_shown", "save_click", "signup_done")
TOOLS = ("home", "one_card", "yes_no", "love", "daily", "three_cards", "celtic_cross")
PLACES = ("limit", "diary")

EVENT_TALLY = """
SELECT name, tool, CASE name WHEN 'plus_view' THEN params->>'place' WHEN 'outcome_answered' THEN params->>'answer'
                   END AS value, count(*)::int AS n
FROM events
WHERE day BETWEEN %(start)s AND %(end)s AND (%(lang)s = 'all' OR lang = %(lang)s)
GROUP BY 1, 2, 3
"""


def event_tally(conn, span: Span, lang: str) -> dict[tuple[str, str | None, str | None], int]:
    """Events of the span by (name, tool, value); value is plus_view's place or outcome_answered's answer."""
    rows = conn.execute(EVENT_TALLY, {"start": span.start, "end": span.end, "lang": lang}).fetchall()
    return {(r["name"], r["tool"], r["value"]): r["n"] for r in rows}


def count(tally: dict, name: str, tool: str | None = None, value: str | None = None) -> int:
    """Events named `name`; with `tool` or `value`, only those."""
    return sum(n for (n_name, n_tool, n_value), n in tally.items()
               if n_name == name and (tool is None or n_tool == tool) and (value is None or n_value == value))


def funnel(now: dict, prev: dict) -> dict:
    """§2.3: every step for all tools and for each tool; signup_done knows no tool, so it is in "all" only."""
    tools = {"all": {step: pair(count(now, step), count(prev, step)) for step in FUNNEL}}
    for tool in TOOLS:
        tools[tool] = {step: pair(count(now, step, tool), count(prev, step, tool)) for step in FUNNEL[:-1]}
    return {"steps": list(FUNNEL), "tools": tools}


def plus(conn, now: Span, prev: Span, lang: str, tally_now: dict, tally_prev: dict) -> dict:
    """§2.5: the Plus card's views by place, and new waitlist entries (a number only)."""
    waitlist = []
    for span in (now, prev):
        since, until = span.bounds()
        waitlist.append(conn.execute("SELECT count(*)::int AS n FROM plus_waitlist WHERE created_at >= %s AND"
                                     " created_at < %s AND (%s = 'all' OR lang = %s)",
                                     (since, until, lang, lang)).fetchone()["n"])
    return {"views": {place: pair(count(tally_now, "plus_view", value=place), count(tally_prev, "plus_view",
                                                                                     value=place))
                      for place in PLACES},
            "waitlist": pair(*waitlist)}


# --- accounts and the tiles (§2.1) ---

ACTIVITY = """
WITH act AS (
    SELECT user_id, (created_at AT TIME ZONE 'UTC')::date AS day FROM readings
    WHERE user_id IS NOT NULL AND created_at >= %(since)s AND created_at < %(until)s
    UNION
    SELECT user_id, day FROM daily_draws WHERE user_id IS NOT NULL AND day BETWEEN %(start)s AND %(end)s)
SELECT count(*)::int AS active, (count(*) FILTER (WHERE days >= 2))::int AS returning
FROM (SELECT user_id, count(DISTINCT day) AS days FROM act GROUP BY user_id) per_account
"""


def new_accounts(conn, span: Span) -> int:
    since, until = span.bounds()
    return conn.execute("SELECT count(*)::int AS n FROM profiles WHERE created_at >= %s AND created_at < %s",
                        (since, until)).fetchone()["n"]


def activity(conn, span: Span) -> dict:
    """{active, returning}: accounts with a reading or a Card of the Day in the span, and those on 2 days or more."""
    since, until = span.bounds()
    return conn.execute(ACTIVITY, {"since": since, "until": until, "start": span.start, "end": span.end}).fetchone()


def tiles(conn, now: Span, prev: Span, act_now: dict, act_prev: dict, tally_now: dict, tally_prev: dict,
          all_now: dict, all_prev: dict, money_block: dict) -> dict:
    """§2.1: readings shown (page language), new and active accounts, AI spend, the cost of one reading (AI spend ÷
    readings shown in all languages; None with no reading), the full cost (AI + fixed costs of the period's days)."""
    ai, fixed_total = money_block["ai_usd"], money_block["fixed"]["total_usd"]
    per_reading = []
    for spent, tally in ((ai["now"], all_now), (ai["prev"], all_prev)):
        readings = count(tally, "reading_shown")
        per_reading.append(usd(spent / readings) if readings else None)
    return {"readings_shown": pair(count(tally_now, "reading_shown"), count(tally_prev, "reading_shown")),
            "new_accounts": pair(new_accounts(conn, now), new_accounts(conn, prev)),
            "active_accounts": pair(act_now["active"], act_prev["active"]),
            "ai_usd": ai, "cost_per_reading_usd": pair(*per_reading),
            "total_usd": pair(usd(ai["now"] + fixed_total["now"]), usd(ai["prev"] + fixed_total["prev"]))}
