"""Stage 8.4 §2.2, §2.7: the fixed costs form's rules, the share of an item in a period, and their storage."""
from datetime import date
from decimal import Decimal

import pytest

from app.admin.costs import (MAX_ITEMS, CostItem, CostsInvalid, as_json, fixed_total, item_cost, load_costs,
                             parse_costs, save_costs)
from app.admin.periods import Span

D = date
VPS = {"name": "VPS", "usd_month": 12, "from": "2026-11-01", "to": None}


def body(*items, budget=None) -> dict:
    return {"items": list(items), "ai_budget_usd_month": budget}


def fields(payload) -> list[str]:
    with pytest.raises(CostsInvalid) as caught:
        parse_costs(payload)
    return caught.value.fields


def test_a_good_form_is_read():
    items, budget = parse_costs(body(VPS, {"name": "  Domain ", "usd_month": 1.25, "from": "2026-01-01",
                                           "to": "2026-12-31"}, budget=30))
    assert items == [CostItem("VPS", Decimal("12.00"), D(2026, 11, 1), None),
                     CostItem("Domain", Decimal("1.25"), D(2026, 1, 1), D(2026, 12, 31))]
    assert budget == Decimal("30.00")
    assert parse_costs(body()) == ([], None)
    assert parse_costs(body({"name": "x", "usd_month": 0, "from": "2026-11-01"}))[0][0].to_day is None  # "to" left out
    assert parse_costs(body(budget=0))[1] == Decimal("0.00")


@pytest.mark.parametrize("change, field", [
    ({"name": ""}, "name"), ({"name": "   "}, "name"), ({"name": "x" * 61}, "name"), ({"name": 5}, "name"),
    ({"usd_month": -0.01}, "usd_month"), ({"usd_month": 100000.01}, "usd_month"), ({"usd_month": 1.005}, "usd_month"),
    ({"usd_month": "12"}, "usd_month"), ({"usd_month": True}, "usd_month"), ({"usd_month": None}, "usd_month"),
    ({"from": None}, "from"), ({"from": "2026-13-01"}, "from"), ({"from": "20261101"}, "from"),
    ({"to": "2026-10-31"}, "to"), ({"to": "soon"}, "to"),
])
def test_each_broken_rule_names_its_field(change, field):
    assert fields(body(VPS, {**VPS, **change})) == [f"items.1.{field}"]


def test_the_limits_that_are_allowed():
    items, _ = parse_costs(body({**VPS, "name": "x" * 60, "usd_month": 100000, "to": "2026-11-01"}))
    assert items[0].usd_month == Decimal("100000.00") and items[0].to_day == D(2026, 11, 1)


def test_the_shape_of_the_body_and_the_list():
    assert fields([]) == ["body"]
    assert fields({"items": []}) == ["body"]
    assert fields({**body(), "extra": 1}) == ["body"]
    assert fields(body(*[VPS] * (MAX_ITEMS + 1))) == ["items"]
    assert len(parse_costs(body(*[VPS] * MAX_ITEMS))[0]) == MAX_ITEMS
    assert fields(body("VPS")) == ["items.0"]
    assert fields(body({**VPS, "color": "red"})) == ["items.0"]
    assert fields(body({"name": "VPS", "usd_month": 1})) == ["items.0"]
    assert fields(body(budget=-1)) == ["ai_budget_usd_month"]
    assert fields(body(budget="30")) == ["ai_budget_usd_month"]
    assert fields(body({**VPS, "name": ""}, budget=100000.5)) == ["items.0.name", "ai_budget_usd_month"]


def test_an_item_costs_its_monthly_sum_over_the_days_of_each_month():
    item = CostItem("VPS", Decimal("31.00"), D(2026, 1, 30), D(2026, 2, 2))
    # 30 and 31 January: 2 × 31/31; 1 and 2 February: 2 × 31/28
    assert round(item_cost(item, Span(D(2026, 1, 1), D(2026, 2, 28))), 6) == Decimal("4.214286")
    assert item_cost(item, Span(D(2026, 2, 3), D(2026, 2, 28))) == 0  # after its last day
    assert item_cost(item, Span(D(2026, 1, 1), D(2026, 1, 29))) == 0  # before its first day
    open_ended = CostItem("VPS", Decimal("30.00"), D(2026, 11, 1), None)
    assert item_cost(open_ended, Span(D(2026, 11, 1), D(2026, 11, 30))) == Decimal("30")
    assert round(item_cost(open_ended, Span(D(2026, 11, 25), D(2026, 12, 1))), 6) == Decimal("6.967742")  # 6×1 + 30/31


def test_the_fixed_total_of_a_period():
    items = [CostItem("VPS", Decimal("30.00"), D(2026, 11, 1), None), CostItem("Old", Decimal("9.00"), D(2026, 1, 1),
                                                                              D(2026, 10, 31))]
    assert fixed_total(items, Span(D(2026, 11, 1), D(2026, 11, 3))) == Decimal("3")
    assert fixed_total([], Span(D(2026, 11, 1), D(2026, 11, 3))) == 0


def test_the_list_is_stored_whole_in_order_and_replaced(db):
    first = [CostItem("VPS", Decimal("12.00"), D(2026, 11, 1), None),
             CostItem("Domain", Decimal("1.25"), D(2026, 1, 1), D(2026, 12, 31))]
    with db.connect() as conn:
        save_costs(conn, first, Decimal("30.00"))
    with db.connect() as conn:
        assert load_costs(conn) == (first, Decimal("30.00"))
        save_costs(conn, first[1:], None)
    with db.connect() as conn:
        assert load_costs(conn) == (first[1:], None)
    assert as_json(first[1:], None) == {"items": [{"name": "Domain", "usd_month": 1.25, "from": "2026-01-01",
                                                   "to": "2026-12-31"}], "ai_budget_usd_month": None}
