"""The diary's Insights (spec 2026-11-28 stage 8.2 §3): "did it come true?" over all time, the readings waiting for a
mark, the cards of a month and whether its summary can be written. Pure functions over rows; no database, no model.
The months, their bounds and the free ones are the calendar's (app/journal.py, stage 8.1)."""
import logging
from collections import Counter
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app import journal

log = logging.getLogger("arcana.insights")

OUTCOMES = ("yes", "partly", "no")
TOPICS = ("love", "work", "self", "decision", "general")  # the order of readings.topic's CHECK
TOPIC_MIN_MARKED = 2      # §3.1: a topic is listed from two marked readings
WAITING_LIMIT = 5         # §3.1: at most five readings waiting for a mark
OUTCOME_AFTER_DAYS = 7    # stage 4.4b, owner decision 13: "did it come true?" opens 00:00 local of the 7th day after
TOP_CARDS = 5             # §3.2: the five most frequent cards of the month
SUITS = ("major", "cups", "pentacles", "swords", "wands")
SUMMARY_MIN_READINGS = 3  # §3.3: the button shows with 3 readings or 7 cards of the day in the month
SUMMARY_MIN_DAILY = 7
SUMMARY_FROM_DAY = 25     # §3.3: the current month from its 25th (local day); the previous one at once


def outcome_stats(rows: list[dict]) -> dict:
    """rows: {"topic", "outcome", "n"} per topic and outcome (repo.outcome_counts). The totals of every marked
    reading, and per topic only where at least TOPIC_MIN_MARKED are marked — most marked first, then TOPICS order.
    A reading without a topic counts in the totals only."""
    totals = dict.fromkeys(OUTCOMES, 0)
    by_topic: dict[str, dict[str, int]] = {}
    for row in rows:
        totals[row["outcome"]] += row["n"]
        if row["topic"] is not None:
            by_topic.setdefault(row["topic"], dict.fromkeys(OUTCOMES, 0))[row["outcome"]] += row["n"]
    topics = [{"topic": topic, "marked": sum(counts.values()), **counts} for topic, counts in by_topic.items()
              if sum(counts.values()) >= TOPIC_MIN_MARKED]
    topics.sort(key=lambda t: (-t["marked"], TOPICS.index(t["topic"])))
    return {"marked": sum(totals.values()), **totals, "by_topic": topics}


def outcome_opens_on(created_at: datetime, tz: ZoneInfo) -> date:
    """The local day "did it come true?" opens for a reading: its local date + OUTCOME_AFTER_DAYS (as the diary)."""
    return created_at.astimezone(tz).date() + timedelta(days=OUTCOME_AFTER_DAYS)


def waiting(rows: list[dict], today: date, tz: ZoneInfo, limit: int = WAITING_LIMIT) -> list[dict]:
    """§3.1: the readings of `rows` (the diary's list, newest first) without a mark whose question has opened, at
    most `limit`; a crisis entry and a reading without an answer never wait for a mark."""
    return [row for row in rows if row["outcome"] is None and row["answer_shown"] in ("model", "fallback")
            and outcome_opens_on(row["created_at"], tz) <= today][:limit]


def month_bounds(first: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """The person's local month as two moments: its first local midnight and the next month's."""
    return (datetime.combine(first, time(0), tzinfo=tz),
            datetime.combine(journal.next_month(first), time(0), tzinfo=tz))


def suit_of(card: dict) -> str:
    """"major" for a major arcanum, else its suit (deck.json)."""
    return "major" if card["arcana"] == "major" else card["suit"]


def month_cards(readings: list[dict], draws: list[dict], deck: dict[str, dict], order: tuple[str, ...]) -> dict:
    """§3.2: every card of the month's readings and cards of the day. The TOP_CARDS most frequent (either
    orientation; a tie goes by the order of the deck), the count of each suit and of the majors, how many came
    reversed, and how many readings and cards of the day there were."""
    drawn = [(card["card_id"], card["reversed"]) for reading in readings for card in reading["cards"]]
    drawn += [(draw["card_id"], draw["reversed"]) for draw in draws]
    unknown = {card_id for card_id, _ in drawn if card_id not in deck}
    if unknown:  # one odd row must not give a 500 (review M-d): skipped, the key logged, nothing personal
        log.warning("month cards: unknown card keys skipped: %s", sorted(unknown))
        drawn = [(card_id, reversed_) for card_id, reversed_ in drawn if card_id in deck]
    counts = Counter(card_id for card_id, _ in drawn)
    rank = {card_id: i for i, card_id in enumerate(order)}
    top = sorted(counts, key=lambda card_id: (-counts[card_id], rank[card_id]))[:TOP_CARDS]
    suits = dict.fromkeys(SUITS, 0)
    for card_id, _ in drawn:
        suits[suit_of(deck[card_id])] += 1
    return {"readings": len(readings), "daily": len(draws), "total": len(drawn),
            "reversed": sum(1 for _, reversed_ in drawn if reversed_),
            "top": [(card_id, counts[card_id]) for card_id in top], "suits": suits}


def summary_state(first: date, today: date, readings: int, daily: int, row: dict | None, now: datetime,
                  stale: timedelta, max_attempts: int) -> str:
    """§3.3, in this order: locked — older than the free months (kept, for Plus); written — the summary exists;
    too_few — fewer than 3 readings and 7 cards of the day; too_early — the current month before its 25th (or a
    month still to come); writing — a generation is running; used_up — max_attempts generations failed; ready."""
    oldest, current = journal.free_months(today)
    if first < oldest:
        return "locked"
    if row is not None and row["text"] is not None:
        return "written"
    if readings < SUMMARY_MIN_READINGS and daily < SUMMARY_MIN_DAILY:
        return "too_few"
    if first > current or (first == current and today.day < SUMMARY_FROM_DAY):
        return "too_early"
    if row is not None and row["started_at"] is not None and now - row["started_at"] < stale:
        return "writing"
    if row is not None and row["attempts"] >= max_attempts:
        return "used_up"
    return "ready"


def summary_opens_on(first: date) -> date:
    """The day the summary of `first`'s month can be written if it is the current month."""
    return first.replace(day=SUMMARY_FROM_DAY)
