"""The month in a few lines (spec 2026-11-28 stage 8.2 §3.3, §4): one call to the reader's provider and model with
the summary prompt, streamed like the reader's answer, in its own thread (flow.Detached: a disconnect does not lose
it). Events: meta, text, replace, fallback, error, done.

- The route has claimed the month (repo.claim_summary) and checked the daily budget; the input is
  compose.summary_messages — never a mark, a note, an answer or a redirected question.
- After the stream the text must be usable: a finished call (not cut by max_tokens, no refusal, no timeout), not
  empty, no [[markers]] and no hit of the live dictionary (strict: the lists for questions without an outcome too,
  as for the card of the day — a summary looks back and never predicts). A Spanish text with a gendered form for the
  reader is rewritten once (flow.rewrite_section, as the reader's sections); a failed rewrite keeps the text.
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
from app.db import DatabaseUnavailable
from app.reader import check, rewrite
from app.reader.engine import Chunk, Failed, run_stream
from app.reader.flow import Detached, log_call, rewrite_section, sse

log = logging.getLogger("arcana.reader")

SUMMARY_MAX_TOKENS = 2000  # as the card of the day: adaptive thinking shares it with the 180 words (review I1)
SUMMARY_MIN_WORDS = 90   # the prompt asks for 120-180; outside this loose band the text is not kept (review I2)
SUMMARY_MAX_WORDS = 240
SUMMARY_MAX_CHARS = 4000  # the column's CHECK (migration 010); 180 words are about 1,100 characters
MARKER = re.compile(r"\[\[|\]\]")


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


def release(ctx, job: SummaryJob) -> None:
    try:
        with ctx.db.connect() as conn:
            repo.release_summary(conn, job.user_id, job.first, job.claim)
    except DatabaseUnavailable:  # the claim frees itself after STREAM_CLAIM_STALE
        log.warning("summary claim not released: the database is unavailable")


def _summary_events(ctx, job: SummaryJob) -> Iterator[str]:
    prompt = ctx.prompts[("summary", job.lang)]
    month = journal.month_key(job.first)
    yield sse("meta", {"month": month, "lang": job.lang, "replay": False, "prompt_version": prompt.version})
    saved = False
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
            try:
                if rewrite.gendered({"summary": text}, job.lang):
                    rewritten = rewrite_section(ctx, job.lang, "summary", text, terms=terms)
                    if rewritten is None:
                        reason = "gender"  # a permanent text keeps no gendered form: not saved unrewritten (M-f)
            except Exception:  # nothing after the stream may lose the finished text (as the reader, Fable I4)
                log.exception("gender rewrite failed")
                reason = "gender"
        if reason == "length":
            log.warning("summary length out of range: %s words", check.word_count(text))
        elif reason is None and not check.length_ok(rewritten or text, check.SUMMARY_WORDS):
            log.info("summary length outside the asked range: %s words", check.word_count(rewritten or text))
        if outcome is not None:  # its own transaction: the paid call is counted whatever happens to the text (M-a)
            try:
                with ctx.db.connect() as conn:
                    log_call(conn, ctx, None, "summary", ctx.reader.model, prompt.version, outcome, SUMMARY_MAX_TOKENS)
            except Exception as exc:
                log.warning("summary call not logged: %s", type(exc).__name__)
        if reason is None:
            try:
                with ctx.db.connect() as conn:
                    kept = repo.save_summary(conn, job.user_id, job.first, rewritten or text, ctx.reader.model,
                                             prompt.version, ctx.clock())
                saved = kept  # only after the commit: a failed commit still releases the claim (M-b)
                reason = None if kept else "gone"  # the account was deleted meanwhile
            except DatabaseUnavailable as exc:
                log.error("summary stream: not saved: %s", exc)
                yield sse("error", {"reason": "db"})
                return
        if reason is not None:
            log.warning("summary of %s not kept: %s", month, reason)
            yield sse("fallback", {"reason": reason})
            yield sse("done", {"saved": False})
            return
        if rewritten:
            yield sse("replace", {"text": rewritten, "reason": "gender"})
        yield sse("done", {"saved": True})
    finally:
        if not saved:
            release(ctx, job)  # the month's summary is not used


def stream_summary(ctx, job: SummaryJob) -> Detached:
    return Detached(_summary_events(ctx, job))


def replay_summary(row: dict, first: date) -> Iterator[str]:
    """A written summary asked again (a second tab, a double press): its saved text, nothing is called."""
    yield sse("meta", {"month": journal.month_key(first), "lang": row["lang"], "replay": True,
                       "prompt_version": row["prompt_version"]})
    yield sse("text", {"text": row["text"]})
    yield sse("done", {"saved": True})
