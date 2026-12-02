"""Stage 8.4 §2.7, §4.2: GET and PUT /api/admin/costs — the fixed costs and the monthly AI budget, replaced whole."""
import uuid

from conftest import make_api
from helpers import bearer

OWNER = uuid.UUID("8b2d0000-0000-4000-8000-0000000000aa")
EMPTY = {"items": [], "ai_budget_usd_month": None}
FORM = {"items": [{"name": "VPS", "usd_month": 12.5, "from": "2026-11-01", "to": None},
                  {"name": "Domain", "usd_month": 1, "from": "2026-01-01", "to": "2026-12-31"}],
        "ai_budget_usd_month": 30}


def owner_api(db):
    return make_api(db, admin_user_ids=frozenset({OWNER}))


def test_nothing_is_set_at_first(db):
    response = owner_api(db).client.get("/api/admin/costs", headers=bearer(OWNER))
    assert (response.status_code, response.json()) == (200, EMPTY)


def test_a_saved_form_comes_back_and_a_new_one_replaces_it_whole(db):
    api = owner_api(db)
    saved = api.client.put("/api/admin/costs", json=FORM, headers=bearer(OWNER))
    want = {"items": [{"name": "VPS", "usd_month": 12.5, "from": "2026-11-01", "to": None},
                      {"name": "Domain", "usd_month": 1.0, "from": "2026-01-01", "to": "2026-12-31"}],
            "ai_budget_usd_month": 30.0}
    assert (saved.status_code, saved.json()) == (200, want)
    assert api.client.get("/api/admin/costs", headers=bearer(OWNER)).json() == want
    second = {"items": [FORM["items"][1]], "ai_budget_usd_month": None}
    assert api.client.put("/api/admin/costs", json=second, headers=bearer(OWNER)).status_code == 200
    assert api.client.get("/api/admin/costs", headers=bearer(OWNER)).json() == {
        "items": [want["items"][1]], "ai_budget_usd_month": None}


def test_a_broken_form_is_422_with_its_fields_and_changes_nothing(db):
    api = owner_api(db)
    api.client.put("/api/admin/costs", json=FORM, headers=bearer(OWNER))
    broken = {"items": [{"name": "", "usd_month": -1, "from": "2026-11-01", "to": "2026-10-01"}],
              "ai_budget_usd_month": 100001}
    response = api.client.put("/api/admin/costs", json=broken, headers=bearer(OWNER))
    assert (response.status_code, response.json()) == (422, {"reason": "invalid", "fields": [
        "items.0.name", "items.0.usd_month", "items.0.to", "ai_budget_usd_month"]})
    assert len(api.client.get("/api/admin/costs", headers=bearer(OWNER)).json()["items"]) == 2


def test_a_body_that_is_not_json_is_422(db):
    response = owner_api(db).client.put("/api/admin/costs", content=b"{nope", headers=bearer(OWNER))
    assert (response.status_code, response.json()) == (422, {"reason": "invalid", "fields": ["body"]})
