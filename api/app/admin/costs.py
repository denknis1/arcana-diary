"""Stage 8.4 §2.2, §2.7, §4.2: the owner's fixed costs and the monthly AI budget — the form's rules (checked again
here: the site checks them too), their storage (fixed_costs, admin_settings), and what an item costs over a period:
for every day of the period inside the item's dates, its USD a month divided by the number of days of that day's month.
"""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from psycopg.types.json import Jsonb

from app.admin.periods import Span, month_days

MAX_ITEMS = 30
NAME_MAX = 60
USD_MAX = Decimal("100000")
CENT = Decimal("0.01")
BUDGET_KEY = "ai_budget_usd_month"
ITEM_KEYS = {"name", "usd_month", "from", "to"}
ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class CostItem:
    name: str
    usd_month: Decimal
    from_day: date
    to_day: date | None


class CostsInvalid(ValueError):
    """422 {"reason": "invalid", "fields": [...]}: every field that broke a rule, e.g. "items.2.name"."""

    def __init__(self, fields: list[str]):
        super().__init__(", ".join(fields))
        self.fields = fields


def _usd(value) -> Decimal | None:
    """A JSON number 0–100 000 with at most two decimals, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    if not amount.is_finite() or not 0 <= amount <= USD_MAX or amount != amount.quantize(CENT):
        return None
    return amount.quantize(CENT)


def _day(value) -> date | None:
    if not isinstance(value, str) or not ISO_DAY.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def parse_costs(body) -> tuple[list[CostItem], Decimal | None]:
    """The body of PUT /api/admin/costs: {"items": [{"name", "usd_month", "from", "to"}], "ai_budget_usd_month"}.
    Raises CostsInvalid with every broken field."""
    if not isinstance(body, dict) or set(body) != {"items", BUDGET_KEY}:
        raise CostsInvalid(["body"])
    raw_items, raw_budget = body["items"], body[BUDGET_KEY]
    fields: list[str] = []
    items: list[CostItem] = []
    if not isinstance(raw_items, list) or len(raw_items) > MAX_ITEMS:
        fields.append("items")
        raw_items = []
    for i, raw in enumerate(raw_items):
        where = f"items.{i}"
        if not isinstance(raw, dict) or not {"name", "usd_month", "from"} <= set(raw) <= ITEM_KEYS:
            fields.append(where)
            continue
        name = raw["name"].strip() if isinstance(raw["name"], str) else ""
        usd = _usd(raw["usd_month"])
        start = _day(raw["from"])
        end = None if raw.get("to") is None else _day(raw["to"])
        bad = [key for key, ok in (("name", 1 <= len(name) <= NAME_MAX), ("usd_month", usd is not None),
                                   ("from", start is not None),
                                   ("to", raw.get("to") is None or (end is not None and (start is None or end >= start))))
               if not ok]
        fields += [f"{where}.{key}" for key in bad]
        if not bad:
            items.append(CostItem(name, usd, start, end))
    budget = None if raw_budget is None else _usd(raw_budget)
    if raw_budget is not None and budget is None:
        fields.append(BUDGET_KEY)
    if fields:
        raise CostsInvalid(fields)
    return items, budget


def item_cost(item: CostItem, span: Span) -> Decimal:
    """The item's share of the period: each day inside both costs usd_month / days of its month."""
    total = Decimal(0)
    for day in span.dates():
        if day >= item.from_day and (item.to_day is None or day <= item.to_day):
            total += item.usd_month / month_days(day)
    return total


def fixed_total(items: list[CostItem], span: Span) -> Decimal:
    return sum((item_cost(item, span) for item in items), Decimal(0))


def as_json(items: list[CostItem], budget: Decimal | None) -> dict:
    return {"items": [{"name": i.name, "usd_month": float(i.usd_month), "from": i.from_day.isoformat(),
                       "to": i.to_day.isoformat() if i.to_day else None} for i in items],
            BUDGET_KEY: float(budget) if budget is not None else None}


def load_costs(conn) -> tuple[list[CostItem], Decimal | None]:
    rows = conn.execute("SELECT name, usd_month, from_day, to_day FROM fixed_costs ORDER BY position").fetchall()
    budget = conn.execute("SELECT value FROM admin_settings WHERE key = %s", (BUDGET_KEY,)).fetchone()
    items = [CostItem(r["name"], r["usd_month"], r["from_day"], r["to_day"]) for r in rows]
    return items, (Decimal(str(budget["value"])).quantize(CENT) if budget else None)


def save_costs(conn, items: list[CostItem], budget: Decimal | None) -> None:
    """The whole list is replaced (spec §4.2); the caller's connection is one transaction."""
    conn.execute("DELETE FROM fixed_costs")
    for position, item in enumerate(items):
        conn.execute("INSERT INTO fixed_costs (name, usd_month, from_day, to_day, position) VALUES (%s, %s, %s, %s, %s)",
                     (item.name, item.usd_month, item.from_day, item.to_day, position))
    if budget is None:
        conn.execute("DELETE FROM admin_settings WHERE key = %s", (BUDGET_KEY,))
    else:
        conn.execute("INSERT INTO admin_settings (key, value) VALUES (%s, %s)"
                     " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", (BUDGET_KEY, Jsonb(float(budget))))
