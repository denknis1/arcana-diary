"""Model input (§2.1, §2.3) and versioned prompt files (§2.4).

Tags are in English for the model; values are in the reading's language. The person's text is HTML-escaped so it
cannot close or open tags; card meanings come only from content/cards (the reader reads only from them).
"""
import html
import logging
from dataclasses import dataclass
from pathlib import Path

from app.cards import label
from app.reader.sections import SECTION_ORDER

log = logging.getLogger("arcana.reader")

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
VERSION_PREFIX = "prompt-version: "
LANGS = ("en", "es")

NO_QUESTION = {"en": "(no question: read the cards as a message about where the person is now)",
               "es": "(sin pregunta: lee las cartas como un mensaje sobre el momento que vive la persona)"}
NO_PAST_QUESTION = {"en": "(no question)", "es": "(sin pregunta)"}
NOT_SPECIFIED = {"en": "not specified", "es": "no indicada"}
TOPIC_LABELS = {
    "en": {"love": "love", "work": "work", "self": "yourself", "decision": "a decision", "general": "general"},
    "es": {"love": "amor", "work": "trabajo", "self": "sobre ti", "decision": "una decisión", "general": "general"},
}
# The four /love chips approved in stage 3 (§8.5)
SITUATIONS = {
    "single": {"en": "single", "es": "sin pareja"},
    "relationship": {"en": "in a relationship", "es": "en pareja"},
    "after_breakup": {"en": "after a breakup", "es": "después de una ruptura"},
    "complicated": {"en": "it's complicated", "es": "es complicado"},
}
POSITION_LABELS = {
    "en": {"past": "past", "present": "present", "path": "where it leads", "card": "single card",
           # stage 8.3 §3 (owner decision 63): the Celtic Cross's places by their classic names; "present" is its first
           "challenge": "challenge", "crown": "crown", "foundation": "foundation", "recent_past": "recent past",
           "near_future": "near future", "self": "you", "environment": "environment",
           "hopes_fears": "hopes and fears", "outcome": "outcome"},
    "es": {"past": "pasado", "present": "presente", "path": "hacia dónde va", "card": "carta única",
           "challenge": "desafío", "crown": "corona", "foundation": "base", "recent_past": "pasado reciente",
           "near_future": "futuro cercano", "self": "tú", "environment": "entorno",
           "hopes_fears": "esperanzas y temores", "outcome": "resultado"},
}
# stage 4.6, owner decision 3: Spanish "al derecho" / "al revés" — "derecha" / "invertida" clash with masculine
# card names ("El Emperador, invertida")
ORIENTATION = {"en": ("upright", "reversed"), "es": ("al derecho", "al revés")}
# stage 4.5 §4: the three cards of a yes/no reading have no time, each is one vote of three
ONE_OF_THREE = {"en": "one of three", "es": "una de tres"}
# stage 8.2 §4: the month summary's input
KIND_LABELS = {
    "en": {"one": "one card", "three": "three cards", "yes_no": "yes or no", "card_page": "one card",
           "celtic_cross": "Celtic Cross"},
    "es": {"one": "una carta", "three": "tres cartas", "yes_no": "sí o no", "card_page": "una carta",
           "celtic_cross": "cruz celta"},
}
SUIT_LABELS = {
    "en": {"major": "major arcana", "cups": "Cups", "pentacles": "Pentacles", "swords": "Swords", "wands": "Wands"},
    "es": {"major": "arcanos mayores", "cups": "Copas", "pentacles": "Oros", "swords": "Espadas", "wands": "Bastos"},
}
CHECKED_SOURCES = ("terms", "model")  # a question the check really classified (as repo.topic_history)
READER_CELTIC = "reader.celtic"  # stage 8.3, owner decision 67: the Celtic Cross's own prompt, reader.celtic.<lang>.md


@dataclass(frozen=True)
class Prompt:
    name: str
    lang: str | None
    version: str
    text: str


def load_prompt(name: str, lang: str | None = None, root: Path = PROMPTS_DIR) -> Prompt:
    filename = f"{name}.{lang}.md" if lang else f"{name}.md"
    raw = (root / filename).read_text(encoding="utf-8")
    first, _, rest = raw.partition("\n")
    if not first.startswith(VERSION_PREFIX):
        raise ValueError(f"{filename}: the first line must be '{VERSION_PREFIX}<version>'")
    return Prompt(name, lang, first[len(VERSION_PREFIX):].strip(), rest.strip())


def load_prompts(root: Path = PROMPTS_DIR) -> dict[tuple[str, str | None], Prompt]:
    prompts = {("guard", None): load_prompt("guard", None, root)}
    for name in ("reader", READER_CELTIC, "followup", "daily", "summary"):
        for lang in LANGS:
            prompts[(name, lang)] = load_prompt(name, lang, root)
    return prompts


def reader_prompt_name(kind: str) -> str:
    """Stage 8.3, owner decision 67: the Celtic Cross is read with reader.celtic.<lang>.md; every other kind with
    reader.<lang>.md (v8, unchanged)."""
    return READER_CELTIC if kind == "celtic_cross" else "reader"


def _escape(text: str) -> str:
    return html.escape(text, quote=False)


def card_votes(reading: dict, base) -> list[str] | None:
    """Stage 4.5 §4: each card's own vote, as a label in the reading's language, for a yes/no reading on three
    cards with a verdict; None otherwise (one card: its vote is the verdict; no verdict: no votes)."""
    if reading.get("verdict") is None or len(reading["cards"]) != 3:
        return None
    return [label(base.vote(card), reading["lang"], base.rules) for card in reading["cards"]]


def _position(excerpt: dict, n_cards: int, lang: str) -> str:
    if excerpt["position"] == "card" and n_cards == 3:
        return ONE_OF_THREE[lang]
    return POSITION_LABELS[lang][excerpt["position"]]


def reading_input(reading: dict, excerpts: list[dict], verdict_label: str | None,
                  votes: list[str] | None = None) -> str:
    """<verdict> only when the reading has one: a yes/no question about health, pregnancy, death, courts or safety
    keeps kind="yes_no" but gets no verdict (§8.1, decision 49), and the prompt says not to answer yes or no; a
    question about another person has one (decision 48).
    votes — card_votes(): a "vote:" line in each card of a three-card yes/no reading (stage 4.5 §4)."""
    lang = reading["lang"]
    question, topic, situation = reading.get("question"), reading.get("topic"), reading.get("situation")
    lines = [
        f'<reading kind="{reading["kind"]}" lang="{lang}" guard_group="{reading["guard_group"]}">',
        f"<question>{_escape(question) if question else NO_QUESTION[lang]}</question>",
        f"<topic>{TOPIC_LABELS[lang][topic] if topic else NOT_SPECIFIED[lang]}</topic>",
        f"<situation>{SITUATIONS[situation][lang] if situation else NOT_SPECIFIED[lang]}</situation>",
        f'<cards count="{len(excerpts)}">',
    ]
    for i, ex in enumerate(excerpts, 1):
        lines += [
            f'<card n="{i}" position="{_position(ex, len(excerpts), lang)}"'
            f' orientation="{ORIENTATION[lang][int(ex["reversed"])]}">',
            f"name: {ex['name']}",
            f"keywords: {', '.join(ex['keywords'])}",
            f"meaning: {ex['meaning']}",
        ]
        if "love" in ex:
            lines.append(f"love: {ex['love']}")
        lines.append(f"advice: {ex['advice']}")
        if votes:
            lines.append(f"vote: {votes[i - 1]}")
        lines.append("</card>")
    lines.append("</cards>")
    if verdict_label:
        lines.append(f'<verdict value="{reading["verdict"]}">{verdict_label}</verdict>')
    lines.append("</reading>")
    return "\n".join(lines)


def history_block(history: list[dict], lang: str) -> str:
    """Stage 4.3 §7: earlier readings on the same topic as background, oldest first — the date, the question and
    the headline only (never a note or an outcome). The person's text is escaped like the question."""
    lines = ["<history>"]
    for item in history:
        question = _escape(item["question"]) if item.get("question") else NO_PAST_QUESTION[lang]
        lines += [f'<past date="{item["day"].isoformat()}">', f"<past_question>{question}</past_question>",
                  f"<past_headline>{_escape(item.get('headline') or '')}</past_headline>", "</past>"]
    lines.append("</history>")
    return "\n".join(lines)


def _with_history(content: str, history: list[dict] | None, lang: str) -> str:
    return f"{history_block(history, lang)}\n{content}" if history else content


def reader_messages(reading: dict, excerpts: list[dict], verdict_label: str | None,
                    history: list[dict] | None = None, votes: list[str] | None = None) -> list[dict]:
    content = _with_history(reading_input(reading, excerpts, verdict_label, votes), history, reading["lang"])
    return [{"role": "user", "content": content}]


def answer_text(sections: dict[str, str]) -> str:
    return "\n\n".join(sections[name] for name in SECTION_ORDER if sections.get(name))


def followup_messages(reading: dict, excerpts: list[dict], verdict_label: str | None, first_answer: str,
                      previous: list[tuple[str, str]], question: str, group: str,
                      history: list[dict] | None = None, votes: list[str] | None = None) -> list[dict]:
    """§2.3: the reading (after the same <history> as the reading had, stage 4.3 §7), the first answer, earlier
    follow-ups, then the new question — no new cards."""
    first = _with_history(reading_input(reading, excerpts, verdict_label, votes), history, reading["lang"])
    messages = [{"role": "user", "content": first}, {"role": "assistant", "content": first_answer}]
    for earlier_question, earlier_answer in previous:
        messages += [{"role": "user", "content": f"<followup>{_escape(earlier_question)}</followup>"},
                     {"role": "assistant", "content": earlier_answer}]
    messages.append({"role": "user", "content": f'<followup guard_group="{group}">{_escape(question)}</followup>'})
    return messages


def daily_messages(excerpt: dict, lang: str) -> list[dict]:
    content = "\n".join([
        f'<daily lang="{lang}">',
        f'<card orientation="{ORIENTATION[lang][int(excerpt["reversed"])]}">',
        f"name: {excerpt['name']}",
        f"keywords: {', '.join(excerpt['keywords'])}",
        f"meaning: {excerpt['meaning']}",
        f"advice: {excerpt['advice']}",
        "</card>",
        "</daily>",
    ])
    return [{"role": "user", "content": content}]


def summary_reading(row: dict, lang: str, base, zone) -> dict:
    """Stage 8.2 §4 for one reading: what may go to the model for the month summary, and nothing else. The date,
    the kind and the cards always; for a question in group ok the topic and the verdict, and the question itself
    only when the check really classified it (as repo.topic_history); a redirected reading (health, safety, another
    person, money) gives its date, kind and cards only. A mark, a note, an answer or the situation is never read
    from the row."""
    item = {"date": row["created_at"].astimezone(zone).date(), "kind": row["kind"],
            "cards": [{"card_id": c["card_id"], "position": c["position"], "reversed": c["reversed"]}
                      for c in row["cards"]],
            "topic": None, "question": None, "verdict": None}
    if row["guard_group"] == "ok":
        item["topic"] = row["topic"]
        item["verdict"] = label(row["verdict"], lang, base.rules) if row.get("verdict") else None
        if row.get("question") and row.get("guard_source") in CHECKED_SOURCES:
            item["question"] = row["question"]
    return item


def _card_line(card: dict, n_cards: int, lang: str, base) -> str:
    three = card["position"] == "card" and n_cards == 3
    position = ONE_OF_THREE[lang] if three else POSITION_LABELS[lang][card["position"]]
    return f"{base.name(card['card_id'], lang)} ({position}, {ORIENTATION[lang][int(card['reversed'])]})"


def summary_messages(first, lang: str, readings: list[dict], draws: list[dict], base, zone, tally: dict) -> list[dict]:
    """Stage 8.2 §4: the ONLY input of the month summary — the month and the language; each reading through
    summary_reading; each card of the day as its date, card and orientation; the counts the site shows (tally:
    insights.month_cards); the keywords of the month's cards from our card base. readings: repo.month_readings
    (answered, no crisis); draws: repo.month_draws. The person's text is escaped like the reader's question."""
    items = []
    for row in readings:
        item = summary_reading(row, lang, base, zone)
        unknown = [c["card_id"] for c in item["cards"] if c["card_id"] not in base.deck]
        if unknown or (item["topic"] and item["topic"] not in TOPIC_LABELS[lang]):
            log.warning("summary input: a reading skipped, unknown key %s", unknown or item["topic"])
            continue  # one odd row must not lose the month (review M-d)
        items.append(item)
    unknown = {d["card_id"] for d in draws if d["card_id"] not in base.deck}
    if unknown:
        log.warning("summary input: cards of the day skipped, unknown keys %s", sorted(unknown))
        draws = [d for d in draws if d["card_id"] not in unknown]
    lines = [f'<month value="{first.year:04d}-{first.month:02d}" lang="{lang}">', f'<readings count="{len(items)}">']
    for item in items:
        lines.append(f'<reading date="{item["date"].isoformat()}" kind="{KIND_LABELS[lang][item["kind"]]}">')
        if item["topic"]:
            lines.append(f"<topic>{TOPIC_LABELS[lang][item['topic']]}</topic>")
        if item["question"]:
            lines.append(f"<question>{_escape(item['question'])}</question>")
        cards = "; ".join(_card_line(card, len(item["cards"]), lang, base) for card in item["cards"])
        lines.append(f"<cards>{cards}</cards>")
        if item["verdict"]:
            lines.append(f"<verdict>{item['verdict']}</verdict>")
        lines.append("</reading>")
    lines += ["</readings>", f'<daily count="{len(draws)}">']
    lines += [f"{d['day'].isoformat()}: {base.name(d['card_id'], lang)}, {ORIENTATION[lang][int(d['reversed'])]}"
              for d in draws]
    lines += ["</daily>", "<tally>",
              "most frequent: " + "; ".join(f"{base.name(card_id, lang)} ×{count}" for card_id, count in tally["top"]),
              ", ".join(f"{SUIT_LABELS[lang][suit]} {count}" for suit, count in tally["suits"].items()),
              f"reversed: {tally['reversed']} of {tally['total']}", "</tally>", "<meanings>"]
    seen = dict.fromkeys([c["card_id"] for item in items for c in item["cards"]] + [d["card_id"] for d in draws])
    lines += [f"{base.name(card_id, lang)}: {', '.join(base.meaning(card_id, lang)['keywords'])}" for card_id in seen]
    lines += ["</meanings>", "</month>"]
    return [{"role": "user", "content": "\n".join(lines)}]
