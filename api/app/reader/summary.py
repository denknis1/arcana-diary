"""The month in a few lines (spec 2026-11-28 stage 8.2 §3.3, §4): one call to the reader's provider and model with
the summary prompt, streamed like the reader's answer, in its own thread (flow.Detached: a disconnect does not lose
it). Events: meta, text, replace, fallback, error, done.

- The route has claimed the month (repo.claim_summary) and checked the daily budget; the input is
  compose.summary_messages — never a mark, a note, an answer or a redirected question.
- After the stream the text must be usable: a finished call (not cut by max_tokens, no refusal, no timeout), not
  empty, no [[markers]] and no hit of the live dictionary (strict: the lists for questions without an outcome too,
  as for the card of the day — a summary looks back and never predicts). A Spanish text with a gendered form for the
  reader is rewritten once (flow.rewrite_section, as the reader's sections); after a failed rewrite the text is
  not kept (after_rewrite, shared with the paid eval).
- A usable text is saved once (repo.save_summary) and stays: the summary of a month is never written again. Anything
  else is not saved: the month is released (repo.release_summary), the site clears what it showed and says it did
  not work this time; the month's summary is not used (spec §3.3). The call is logged in llm_calls (purpose
  "summary", in the daily budget), with no text.
"""
import logging
import re
from dataclasses import dataclass
from datetime import date
from typing import Iterator

from app import journal, repo
from app.config import SUMMARY_ATTEMPTS
from app.db import DatabaseUnavailable
from app.reader import check, rewrite
from app.reader.engine import Chunk, Failed, run_stream
from app.reader.flow import READER_MAX_TOKENS, Detached, call_reached, log_call, rewrite_sections, sse

log = logging.getLogger("arcana.reader")

SUMMARY_MAX_TOKENS = READER_MAX_TOKENS  # 4000: adaptive thinking shares it with the 180 words; 2000 was all spent on
#                                         thinking in 2 of 8 Spanish months of the paid eval (empty text, a cut)
SUMMARY_MIN_WORDS = 90   # the prompt asks for 120-180; outside this loose band the text is not kept (review I2)
SUMMARY_MAX_WORDS = 240
SUMMARY_MAX_CHARS = 4000  # the column's CHECK (migration 010); 180 words are about 1,100 characters
MARKER = re.compile(r"\[\[|\]\]")
PARAGRAPHS = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class SummaryJob:
    user_id: object
    first: date
    lang: str
    messages: list[dict]
    claim: object  # the started_at that repo.claim_summary returned: the generation releases only its own claim


def failure(text: str, outcome, terms, lang: str) -> str | None:
    """Why the text cannot be kept (None when it can): the call failed, was cut or refused; it is empty or longer than
    the column holds, or far outside the asked 120-180 words (under SUMMARY_MIN_WORDS or over SUMMARY_MAX_WORDS);
    it has a marker; or a live-dictionary claim. Reasons only, never any text."""
    if isinstance(outcome, Failed):
        return outcome.reason
    if outcome is None or outcome.result.stop_reason == "max_tokens":
        return "cut"
    return text_problem(text, terms, lang)


def text_problem(text: str, terms, lang: str) -> str | None:
    """The checks on the text itself: after the stream, and again on a rewritten text."""
    if not text:
        return "empty"
    if len(text) > SUMMARY_MAX_CHARS:
        return "long"
    if MARKER.search(text):
        return "markers"
    if not SUMMARY_MIN_WORDS <= check.word_count(text) <= SUMMARY_MAX_WORDS:
        return "length"
    if check.banned_in(text, terms, lang):
        return "banned"
    return None


def paid(outcome) -> bool:
    """Whether the call was billed, so it uses one of the month's attempts (owner, final review I3): it reached the
    model (flow.call_reached), or it was refused (a refusal is billed even before any text, re-review N1), or the
    provider reported tokens for it."""
    result = getattr(outcome, "result", None)
    return (call_reached(outcome) or getattr(outcome, "reason", None) == "refusal"
            or bool(result and (result.tokens_in or result.tokens_out)))


def release(ctx, job: SummaryJob, give_back: bool = False) -> bool:
    """Frees the generation's own claim; `give_back`: the attempt was not paid (it never reached the model, or the
    text could not be saved), so it does not count. True when the month has no attempts left."""
    try:
        with ctx.db.connect() as conn:
            attempts = repo.release_summary(conn, job.user_id, job.first, job.claim, give_back)
        return attempts is not None and attempts >= SUMMARY_ATTEMPTS
    except DatabaseUnavailable:  # the claim frees itself after STREAM_CLAIM_STALE
        log.warning("summary claim not released: the database is unavailable")
        return False


def rewrite_paragraphs(ctx, lang: str, text: str, terms) -> str | None:
    """The Spanish gender rewrite, paragraph by paragraph (the reader's helper takes one paragraph; a whole text would
    come back as one block). The rewritten text, or None when a gendered paragraph could not be rewritten or the
    paragraph count changed."""
    return paragraphs_rewritten(lambda todo: rewrite_sections(ctx, lang, todo, terms), lang, text)


def paragraphs_rewritten(rewrite_all, lang: str, text: str) -> str | None:
    """rewrite_paragraphs with the rewrite call given ({name: paragraph} -> {name: new paragraph} for those
    rewritten): the API passes flow.rewrite_sections, the paid eval its own metered rewriter."""
    parts = [p.strip() for p in PARAGRAPHS.split(text.strip())]
    hits = rewrite.gendered({str(i): p for i, p in enumerate(parts)}, lang)
    new = rewrite_all({name: parts[int(name)] for name in hits})
    if any(name not in new for name in hits):
        return None
    joined = "\n\n".join(new.get(str(i), p) for i, p in enumerate(parts))
    return joined if len(PARAGRAPHS.split(joined)) == len(parts) else None


def after_rewrite(text: str, terms, lang: str, rewrite_text) -> tuple[str | None, str | None]:
    """A usable text after the Spanish gender rewrite: (why it cannot be kept or None, the rewritten text or None).
    A text without a gendered form for the reader stays as it is. A gendered one must be rewritten (`rewrite_text`:
    text -> rewritten text or None): a failed rewrite is "gender" — a permanent text keeps no gendered form (M-f) —
    and a rewritten text goes through the same checks as after the stream. Shared by the API and the paid eval."""
    try:
        if not rewrite.gendered({"summary": text}, lang):
            return None, None
        rewritten = rewrite_text(text)
        if rewritten is None:
            return "gender", None
        return text_problem(rewritten, terms, lang), rewritten
    except Exception:  # nothing after the stream may lose the finished text (as the reader, Fable I4)
        log.exception("gender rewrite failed")
        return "gender", None


def used_up(spent: bool) -> dict:
    """The site learns at once that the month has no attempts left (the button is not shown again)."""
    return {"used_up": True} if spent else {}


def _summary_events(ctx, job: SummaryJob) -> Iterator[str]:
    prompt = ctx.prompts[("summary", job.lang)]
    month = journal.month_key(job.first)
    yield sse("meta", {"month": month, "lang": job.lang, "replay": False, "prompt_version": prompt.version})
    saved = False
    give_back = False  # the attempt did not reach the model, or the text could not be saved: it is not counted
    try:
        parts, outcome = [], None
        for item in run_stream(ctx.reader, prompt.text, job.messages, SUMMARY_MAX_TOKENS,
                               ctx.settings.first_token_timeout_s):
            if isinstance(item, Chunk):
                parts.append(item.text)
                yield sse("text", {"text": item.text})
            else:
                outcome = item
        text = "".join(parts).strip()
        terms = check.live_terms(ctx.terms, job.lang)  # no group: strict, as the card of the day
        reason = failure(text, outcome, terms, job.lang)
        rewritten = None
        if reason is None:
            reason, rewritten = after_rewrite(text, terms, job.lang,
                                              lambda t: rewrite_paragraphs(ctx, job.lang, t, terms))
        if reason == "length":
            log.warning("summary length out of range: %s words", check.word_count(text))
        elif reason is None and not check.length_ok(rewritten or text, check.SUMMARY_WORDS):
            log.info("summary length outside the asked range: %s words", check.word_count(rewritten or text))
        give_back = outcome is not None and not paid(outcome)
        if outcome is not None:  # its own transaction: the paid call is counted whatever happens to the text (M-a)
            try:
                with ctx.db.connect() as conn:
                    log_call(conn, ctx, None, "summary", ctx.reader.model, prompt.version, outcome, SUMMARY_MAX_TOKENS)
            except Exception as exc:
                log.warning("summary call not logged: %s", type(exc).__name__)
        if reason is None:
            try:
                give_back = True  # our own failure to save the text is not the person's attempt
                with ctx.db.connect() as conn:
                    kept = repo.save_summary(conn, job.user_id, job.first, rewritten or text, ctx.reader.model,
                                             prompt.version, ctx.clock())
                saved = kept  # only after the commit: a failed commit still releases the claim (M-b)
                reason = None if kept else "gone"  # the account was deleted meanwhile
            except DatabaseUnavailable as exc:
                log.error("summary stream: not saved: %s", exc)
                yield sse("error", {"reason": "db", **used_up(release(ctx, job, True))})
                return
        if reason is not None:
            log.warning("summary of %s not kept: %s", month, reason)
            yield sse("fallback", {"reason": reason, **used_up(release(ctx, job, give_back))})
            yield sse("done", {"saved": False})
            return
        if rewritten:
            yield sse("replace", {"text": rewritten, "reason": "gender"})
        yield sse("done", {"saved": True})
    finally:
        if not saved:
            release(ctx, job, give_back)  # the month's summary is not used (a no-op after an earlier release)


def stream_summary(ctx, job: SummaryJob) -> Detached:
    return Detached(_summary_events(ctx, job))


def replay_summary(row: dict, first: date) -> Iterator[str]:
    """A written summary asked again (a second tab, a double press): its saved text, nothing is called."""
    yield sse("meta", {"month": journal.month_key(first), "lang": row["lang"], "replay": True,
                       "prompt_version": row["prompt_version"]})
    yield sse("text", {"text": row["text"]})
    yield sse("done", {"saved": True})
