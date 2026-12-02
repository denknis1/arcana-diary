"""Stage 8.4 §3: /api/admin/* answers only the accounts of ADMIN_USER_IDS; anyone else gets exactly the answer of an
unknown /api/ address — never 401, 403, 405 or 422 — and every answer is no-store."""
import uuid

import pytest

from conftest import make_api
from helpers import OTHER_KEY, FakeJwks, bearer, guest_headers

OWNER = uuid.UUID("8b2d0000-0000-4000-8000-0000000000aa")
STRANGER = uuid.UUID("8b2d0000-0000-4000-8000-0000000000bb")
ADMIN_GETS = ["/api/admin/costs", "/api/admin/summary"]
BAD_PUT = {"items": "nope"}


def admin_api(db, **overrides):
    return make_api(db, **{"admin_user_ids": frozenset({OWNER}), **overrides})


def unknown(api):
    response = api.client.get("/api/no-such-address")
    assert response.status_code == 404
    return response.json()


@pytest.mark.parametrize("path", ADMIN_GETS)
def test_the_owner_gets_the_data_with_no_store(db, path):
    api = admin_api(db)
    response = api.client.get(path, headers=bearer(OWNER))
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ADMIN_GETS)
@pytest.mark.parametrize("who", ["nobody", "guest", "stranger", "anonymous", "expired", "forged", "empty"])
def test_anyone_else_gets_the_answer_of_an_unknown_address(db, path, who):
    api = admin_api(db)
    headers = {"nobody": {}, "guest": guest_headers(uuid.uuid4()), "stranger": bearer(STRANGER),
               "anonymous": bearer(OWNER, is_anonymous=True), "expired": bearer(OWNER, expires_in=-3600),
               "forged": bearer(OWNER, key=OTHER_KEY), "empty": {"Authorization": "Bearer "}}[who]
    response = api.client.get(path, headers=headers)
    assert (response.status_code, response.json()) == (404, unknown(api))
    assert response.headers["cache-control"] == "no-store"
    assert "www-authenticate" not in response.headers


@pytest.mark.parametrize("path", ADMIN_GETS)
def test_the_admin_off_hides_it_even_from_the_owner(db, path):
    for api in (admin_api(db, admin_user_ids=frozenset()),  # ADMIN_USER_IDS empty
                admin_api(db, supabase_url=""),  # sign-in off: no token can be checked
                admin_api(db, jwks=FakeJwks(fail=True))):  # the sign-in keys cannot be fetched
        response = api.client.get(path, headers=bearer(OWNER))
        assert (response.status_code, response.json()) == (404, unknown(api))


def test_nothing_is_validated_before_the_check(db):
    api = admin_api(db)
    put = api.client.put("/api/admin/costs", json=BAD_PUT, headers=bearer(STRANGER))
    assert (put.status_code, put.json()) == (404, unknown(api))
    assert api.client.put("/api/admin/costs", json=BAD_PUT, headers=bearer(OWNER)).status_code == 422
    get = api.client.get("/api/admin/summary", params={"period": "year"}, headers=bearer(STRANGER))
    assert (get.status_code, get.json()) == (404, unknown(api))


@pytest.mark.parametrize("method, path", [("DELETE", "/api/admin/costs"), ("POST", "/api/admin/costs"),
                                          ("POST", "/api/admin/summary"),
                                          ("GET", "/api/admin"), ("GET", "/api/admin/"), ("GET", "/api/admin/users")])
def test_other_methods_and_addresses_look_unknown_even_to_the_owner(db, method, path):
    api = admin_api(db)
    for headers in ({}, bearer(OWNER)):
        response = api.client.request(method, path, headers=headers)
        assert (response.status_code, response.json()) == (404, unknown(api))
