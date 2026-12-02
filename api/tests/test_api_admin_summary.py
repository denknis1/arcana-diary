"""Stage 8.4 §3, §4.1, §8: GET /api/admin/summary — its parameters, its whole shape, and a whitelist of its keys:
numbers and labels only, never an e-mail, an account or device id, a text or a push address."""
import uuid
from datetime import date

import pytest

from admin_rows import card, event, llm_call, profile, reading
from app import repo
from conftest import make_api
from helpers import bearer

OWNER = uuid.UUID("8b2d0000-0000-4000-8000-0000000000aa")
D = date

# every key the answer may have, at any depth (spec §3, §8); a new key must be added here on purpose
KEYS = {
    "period", "key", "lang", "today", "now", "prev", "from", "to", "days", "cloudflare_url",
    "tiles", "readings_shown", "new_accounts", "active_accounts", "ai_usd", "cost_per_reading_usd", "total_usd",
    "money", "by_day", "day", "reader", "followup", "daily", "guard", "rewrite", "summary", "total", "by_model", "model",
    "calls", "tokens_in", "tokens_out", "usd", "usd_per_call", "spent_usd", "limit_usd", "forecast", "month_spent_usd",
    "avg_day_usd", "days_left", "forecast_usd", "budget_usd", "fixed", "items", "name", "usd_month", "usd_period",
    "funnel", "steps", "tools", "all", "home", "one_card", "yes_no", "love", "three_cards", "celtic_cross", "tool_view",
    "draw_click", "cards_revealed", "reading_shown", "save_click", "signup_done",
    "retention", "returning", "newcomers", "d1_7", "d8_30", "eligible", "returned", "accounts", "guests", "felt",
    "guests_partial", "push", "subscribed_accounts", "subscribed_guests", "enabled", "clicks", "summaries", "outcomes",
    "yes", "partly", "no",
    "plus", "views", "limit", "diary", "waitlist",
    "quality", "latency_ms", "first_token", "p50", "p90", "refusals", "category", "fallback", "answered", "redirects",
    "topic", "person", "crisis",  # redirects; "money" is listed above
}


def keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


def owner_api(db, **overrides):
    return make_api(db, **{"admin_user_ids": frozenset({OWNER}), **overrides})


def summary(api, **params):
    response = api.client.get("/api/admin/summary", params=params, headers=bearer(OWNER))
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response


def test_the_defaults_are_seven_days_and_all_languages(db):
    body = summary(owner_api(db)).json()
    assert body["period"] == {"key": "7d", "lang": "all", "today": "2026-11-20",
                              "now": {"from": "2026-11-14", "to": "2026-11-20", "days": 7},
                              "prev": {"from": "2026-11-07", "to": "2026-11-13", "days": 7}}
    assert body["cloudflare_url"] is None
    assert body["tiles"]["readings_shown"] == {"now": 0, "prev": 0}  # an empty database: zeros, no error
    assert len(body["money"]["by_day"]) == 7


@pytest.mark.parametrize("params, fields", [({"period": "year"}, ["period"]), ({"lang": "fr"}, ["lang"]),
                                            ({"period": "", "lang": "ALL"}, ["period", "lang"])])
def test_another_value_is_422_for_the_owner(db, params, fields):
    response = owner_api(db).client.get("/api/admin/summary", params=params, headers=bearer(OWNER))
    assert (response.status_code, response.json()) == (422, {"reason": "invalid", "fields": fields})


def test_each_period_and_language_is_accepted(db):
    api = owner_api(db)
    for period in ("today", "7d", "30d", "month", "prev_month"):
        for lang in ("all", "en", "es"):
            assert summary(api, period=period, lang=lang).json()["period"]["key"] == period


def test_the_cloudflare_link_and_the_daily_ceiling_come_from_the_settings(db):
    url = "https://dash.cloudflare.com/abc/web-analytics"
    body = summary(owner_api(db, admin_cloudflare_url=url, daily_budget_usd=2.5)).json()
    assert body["cloudflare_url"] == url and body["money"]["today"] == {"spent_usd": 0.0, "limit_usd": 2.5}


def test_a_full_answer_has_only_whitelisted_keys_and_nothing_personal(db):
    api = owner_api(db)
    secret_email, endpoint = "secret-person@example.com", "https://push.example/secret-endpoint"
    with api.db.connect() as conn:
        user = profile(conn, D(2026, 11, 15))
        reading(conn, D(2026, 11, 15), user)
        reading(conn, D(2026, 11, 16), lang="es", shown="fallback")
        card(conn, D(2026, 11, 16), user, felt="yes")
        conn.execute("UPDATE readings SET note = 'my private note'")
        conn.execute("INSERT INTO plus_waitlist (email, lang, user_id, created_at) VALUES (%s, 'en', %s, now())",
                     (secret_email, user))
        conn.execute("INSERT INTO push_subscriptions (user_id, endpoint, p256dh, auth, lang, tz, hour, created_at,"
                     " active_at) VALUES (%s, %s, 'k', 'a', 'en', 'UTC', 8, now(), now())", (user, endpoint))
        llm_call(conn, D(2026, 11, 20), 0.01, ms=(300, 2000), refusal="cyber", hour=1)
        event(conn, D(2026, 11, 15), "reading_shown", "love", ms_from_draw=10)
        event(conn, D(2026, 11, 15), "plus_view", place="limit")
        event(conn, D(2026, 11, 15), "outcome_answered", after_days=7, answer="yes")
        repo.count_guard_event(conn, D(2026, 11, 15), "en", "crisis", "model")
    api.client.put("/api/admin/costs", json={"items": [{"name": "VPS", "usd_month": 30, "from": "2026-11-01",
                                                        "to": None}], "ai_budget_usd_month": 20}, headers=bearer(OWNER))
    response = summary(api)
    body, text = response.json(), response.text
    assert keys(body) <= KEYS, keys(body) - KEYS
    assert set(body) == {"period", "cloudflare_url", "tiles", "money", "funnel", "retention", "plus", "quality"}
    for private in (secret_email, endpoint, str(user), "What should I focus on", "my private note", "guest_id",
                    "user_id", "email", "endpoint", "question"):
        assert private not in text
    assert body["tiles"]["readings_shown"] == {"now": 1, "prev": 0}
    assert body["money"]["fixed"]["total_usd"] == {"now": 7.0, "prev": 7.0}
    assert body["money"]["forecast"]["budget_usd"] == 20.0
    assert body["quality"]["redirects"]["crisis"] == {"now": 1, "prev": 0}
    assert body["quality"]["refusals"] == [{"category": "cyber", "now": 1, "prev": 0}]
    assert body["retention"]["push"]["subscribed_accounts"] == 1
