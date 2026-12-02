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
from app.housekeeping import KEEP_GUEST_DAILY_DRAWS_DAYS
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


# --- retention (§2.4) ---

OUTCOMES = ("yes", "partly", "no")

NEWCOMERS = """
WITH born AS (
    SELECT user_id, (created_at AT TIME ZONE 'UTC')::date AS born FROM profiles
    WHERE created_at >= %(since)s AND created_at < %(until)s),
act AS (
    SELECT r.user_id, (r.created_at AT TIME ZONE 'UTC')::date AS day FROM readings r JOIN born b USING (user_id)
    UNION
    SELECT d.user_id, d.day FROM daily_draws d JOIN born b USING (user_id)),
flags AS (
    SELECT b.born + 7 < %(today)s AS ended_7, b.born + 30 < %(today)s AS ended_30,
           EXISTS (SELECT 1 FROM act a WHERE a.user_id = b.user_id AND a.day - b.born BETWEEN 1 AND 7) AS back_7,
           EXISTS (SELECT 1 FROM act a WHERE a.user_id = b.user_id AND a.day - b.born BETWEEN 8 AND 30) AS back_30
    FROM born b)
SELECT (count(*) FILTER (WHERE ended_7))::int AS eligible_7, (count(*) FILTER (WHERE ended_7 AND back_7))::int AS back_7,
       (count(*) FILTER (WHERE ended_30))::int AS eligible_30,
       (count(*) FILTER (WHERE ended_30 AND back_30))::int AS back_30
FROM flags
"""


def newcomers(conn, span: Span, today: date) -> dict:
    """§2.4: of the accounts created in the span, those active 1–7 and 8–30 days after their first day; only
    accounts whose window has ended count (eligible)."""
    since, until = span.bounds()
    return conn.execute(NEWCOMERS, {"since": since, "until": until, "today": today}).fetchone()


def daily_cards(conn, span: Span) -> dict:
    row = conn.execute("SELECT (count(*) FILTER (WHERE user_id IS NOT NULL))::int AS accounts,"
                       " (count(*) FILTER (WHERE user_id IS NULL))::int AS guests,"
                       " (count(*) FILTER (WHERE felt IS NOT NULL))::int AS felt"
                       " FROM daily_draws WHERE day BETWEEN %s AND %s", (span.start, span.end)).fetchone()
    return dict(row)


def retention(conn, now: Span, prev: Span, today: date, act_now: dict, act_prev: dict, tally_now: dict,
              tally_prev: dict, all_now: dict, all_prev: dict) -> dict:
    """§2.4. act_*: activity(); tally_*: event_tally() with the page's language (summaries, outcomes); all_*:
    event_tally() of all languages (reminders)."""
    born_now, born_prev = newcomers(conn, now, today), newcomers(conn, prev, today)
    cards_now, cards_prev = daily_cards(conn, now), daily_cards(conn, prev)
    subs = conn.execute("SELECT (count(*) FILTER (WHERE user_id IS NOT NULL))::int AS accounts,"
                        " (count(*) FILTER (WHERE user_id IS NULL))::int AS guests FROM push_subscriptions").fetchone()
    return {
        "returning": pair(act_now["returning"], act_prev["returning"]),
        "newcomers": {
            "d1_7": {"eligible": pair(born_now["eligible_7"], born_prev["eligible_7"]),
                     "returned": pair(born_now["back_7"], born_prev["back_7"])},
            "d8_30": {"eligible": pair(born_now["eligible_30"], born_prev["eligible_30"]),
                      "returned": pair(born_now["back_30"], born_prev["back_30"])}},
        "daily": {"accounts": pair(cards_now["accounts"], cards_prev["accounts"]),
                  "guests": pair(cards_now["guests"], cards_prev["guests"]),
                  "felt": pair(cards_now["felt"], cards_prev["felt"]),
                  # guest cards of the day are kept 60 days (housekeeping): older days are missing some
                  "guests_partial": prev.start < today - timedelta(days=KEEP_GUEST_DAILY_DRAWS_DAYS)},
        "push": {"subscribed_accounts": subs["accounts"], "subscribed_guests": subs["guests"],
                 "enabled": pair(count(all_now, "push_enabled"), count(all_prev, "push_enabled")),
                 "clicks": pair(count(all_now, "push_click"), count(all_prev, "push_click"))},
        "summaries": pair(count(tally_now, "summary_create"), count(tally_prev, "summary_create")),
        "outcomes": {answer: pair(count(tally_now, "outcome_answered", value=answer),
                                  count(tally_prev, "outcome_answered", value=answer)) for answer in OUTCOMES},
    }


# --- quality and safety (§2.6) ---

REDIRECTS = {"redirect_money": "money", "redirect_topic": "topic", "redirect_person": "person", "crisis": "crisis"}

LATENCY = """
SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY ms_first_token) AS first_p50,
       percentile_cont(0.9) WITHIN GROUP (ORDER BY ms_first_token) AS first_p90,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY ms_total) AS total_p50,
       percentile_cont(0.9) WITHIN GROUP (ORDER BY ms_total) AS total_p90
FROM llm_calls WHERE purpose = 'reader' AND created_at >= %s AND created_at < %s
"""

READINGS_SHOWN = """
WITH rolled AS (
    SELECT day, lang, answer_shown, n FROM readings_daily WHERE day BETWEEN %(start)s AND %(end)s),
live AS (
    SELECT (created_at AT TIME ZONE 'UTC')::date AS day, lang, coalesce(answer_shown, 'none') AS answer_shown,
           count(*)::int AS n
    FROM readings WHERE created_at >= %(since)s AND created_at < %(until)s GROUP BY 1, 2, 3)
SELECT answer_shown, sum(n)::int AS n FROM (
    SELECT * FROM rolled UNION ALL SELECT * FROM live WHERE day NOT IN (SELECT day FROM rolled)) days
WHERE %(lang)s = 'all' OR lang = %(lang)s
GROUP BY 1
"""


def latency(conn, span: Span) -> dict:
    row = conn.execute(LATENCY, span.bounds()).fetchone()
    return {key: None if row[key] is None else round(row[key]) for key in row}


def refusals(conn, span: Span) -> dict[str, int]:
    since, until = span.bounds()
    rows = conn.execute("SELECT refusal_category AS category, count(*)::int AS n FROM llm_calls"
                        " WHERE refusal_category IS NOT NULL AND created_at >= %s AND created_at < %s GROUP BY 1",
                        (since, until)).fetchall()
    return {r["category"]: r["n"] for r in rows}


def shown(conn, span: Span, lang: str) -> dict[str, int]:
    """Readings of the span by what was shown (model, fallback, crisis, none)."""
    since, until = span.bounds()
    rows = conn.execute(READINGS_SHOWN, {"start": span.start, "end": span.end, "since": since, "until": until,
                                         "lang": lang}).fetchall()
    return {r["answer_shown"]: r["n"] for r in rows}


def redirects(conn, span: Span, lang: str) -> dict[str, int]:
    rows = conn.execute("SELECT guard_group, sum(count)::int AS n FROM guard_events WHERE day BETWEEN %s AND %s"
                        " AND (%s = 'all' OR lang = %s) GROUP BY 1",
                        (span.start, span.end, lang, lang)).fetchall()
    found = {r["guard_group"]: r["n"] for r in rows}
    return {label: found.get(group, 0) for group, label in REDIRECTS.items()}


def quality(conn, now: Span, prev: Span, lang: str) -> dict:
    """§2.6: the reader's timings (median and 90th percentile, ms), the model's refusals by category, the share of
    readings answered by the card base (fallback of model + fallback), the question check's redirects by group."""
    lat_now, lat_prev = latency(conn, now), latency(conn, prev)
    ref_now, ref_prev = refusals(conn, now), refusals(conn, prev)
    shown_now, shown_prev = shown(conn, now, lang), shown(conn, prev, lang)
    red_now, red_prev = redirects(conn, now, lang), redirects(conn, prev, lang)
    answered = lambda s: s.get("model", 0) + s.get("fallback", 0)  # noqa: E731
    return {
        "latency_ms": {"first_token": {"p50": pair(lat_now["first_p50"], lat_prev["first_p50"]),
                                       "p90": pair(lat_now["first_p90"], lat_prev["first_p90"])},
                       "total": {"p50": pair(lat_now["total_p50"], lat_prev["total_p50"]),
                                 "p90": pair(lat_now["total_p90"], lat_prev["total_p90"])}},
        "refusals": [{"category": c, "now": ref_now.get(c, 0), "prev": ref_prev.get(c, 0)}
                     for c in sorted(set(ref_now) | set(ref_prev), key=lambda c: (-ref_now.get(c, 0), c))],
        "fallback": {"fallback": pair(shown_now.get("fallback", 0), shown_prev.get("fallback", 0)),
                     "answered": pair(answered(shown_now), answered(shown_prev))},
        "redirects": {label: pair(red_now[label], red_prev[label]) for label in REDIRECTS.values()},
    }
