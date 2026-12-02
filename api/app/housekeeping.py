"""Background work inside the API process (§4.3, §8.8), no separate queue:

- migrations at start, retried every 30 s while the database is unreachable (requests meanwhile get 503);
- the hourly cleanup (CLEANUP_INTERVAL_S): expired guest readings with their follow-ups, expired claim tokens,
  old deleted-account marks, follow-up crisis tombstones older than a day, stale counters and caches, old logs, events older than 13 months, Plus waitlist requests older than 12;
  stage 8.1: guest cards of the day after 60 days, guest browser reminders 90 days after the last visit (an
  account's cards and reminders stay until the account is deleted);
- freeing follow-ups cut by a restart (no answer, stale) and giving paid ones back to their owner;
- stage 8.4: before the cleanup, the daily totals of the admin page (llm_daily, readings_daily) for the last 3
  finished UTC days (rollup_daily);
- the card-of-the-day job (app.daily.daily_loop);
- stage 8.1: the morning reminder job (app.push.push_loop), only with VAPID keys in deploy/.env.
"""
import asyncio
import logging
from datetime import datetime, time, timedelta, timezone

from app import limits, repo
from app.daily import daily_loop
from app.push import push_loop
from app.db import Database, DatabaseUnavailable, migrate

log = logging.getLogger("arcana.housekeeping")

KEEP_USAGE_DAYS = 2           # address hashes with an old salt link to nothing
KEEP_DAILY_CACHE_DAYS = 62  # stage 8.1 (owner decision 54): the calendar shows the text read that morning, two months
KEEP_GUEST_DAILY_DRAWS_DAYS = 60  # stage 8.1: a guest's cards of the day (an account keeps its own until deletion)
KEEP_GUEST_PUSH_DAYS = 90         # stage 8.1: a guest's browser reminder without a Card of the Day visit
KEEP_LLM_CALLS_DAYS = 90      # no texts; enough for cost and latency reviews
KEEP_GUARD_EVENTS_DAYS = 365  # counts only
KEEP_EVENTS_DAYS = 396        # 13 months: owner decision 23.11.2026 (stage 4.9)
KEEP_WAITLIST_DAYS = 365      # Plus waitlist requests: 12 months (stage 4.9)
KEEP_TOMBSTONE_DAYS = 1       # follow-up crisis tombstones: owner decision 22.11.2026
KEEP_DELETED_ACCOUNTS_DAYS = 8  # longer than the longest Supabase access token (7 days): stage 4.3 §8
MIGRATE_RETRY_S = 30.0
ROLLUP_DAYS = 3               # stage 8.4 §5.2: the daily totals of the last 3 finished UTC days are recomputed each run

# stage 8.4 §5.2: one finished UTC day per row; the same grouping as migration 012's first fill
LLM_ROLLUP = ("INSERT INTO llm_daily (day, purpose, model, calls, tokens_in, tokens_out, cost_usd)"
              " SELECT (created_at AT TIME ZONE 'UTC')::date, purpose, model, count(*), coalesce(sum(tokens_in), 0),"
              " coalesce(sum(tokens_out), 0), coalesce(sum(cost_usd), 0) FROM llm_calls"
              " WHERE created_at >= %s AND created_at < %s GROUP BY 1, 2, 3")
READINGS_ROLLUP = ("INSERT INTO readings_daily (day, lang, kind, answer_shown, n)"
                   " SELECT (created_at AT TIME ZONE 'UTC')::date, lang, kind, coalesce(answer_shown, 'none'), count(*)"
                   " FROM readings WHERE created_at >= %s AND created_at < %s GROUP BY 1, 2, 3, 4")


def rollup_daily(db: Database, now: datetime) -> dict[str, int]:
    """Stage 8.4 §5.2: recompute llm_daily and readings_daily for the last ROLLUP_DAYS finished UTC days — delete
    those days and insert them again, in one transaction. A missed run is caught up by the next one; a repeated run
    changes nothing. Runs before delete_expired, so a day is totalled while its llm_calls rows are still there."""
    today = now.astimezone(timezone.utc).date()
    first = today - timedelta(days=ROLLUP_DAYS)
    since = datetime.combine(first, time(0), tzinfo=timezone.utc)
    until = datetime.combine(today, time(0), tzinfo=timezone.utc)
    with db.connect() as conn:
        conn.execute("DELETE FROM llm_daily WHERE day >= %s AND day < %s", (first, today))
        llm = conn.execute(LLM_ROLLUP, (since, until)).rowcount
        conn.execute("DELETE FROM readings_daily WHERE day >= %s AND day < %s", (first, today))
        readings = conn.execute(READINGS_ROLLUP, (since, until)).rowcount
    counts = {"llm_daily": llm, "readings_daily": readings}
    log.info("rollup: %s", counts)
    return counts


def delete_expired(db: Database, now: datetime) -> dict[str, int]:
    today = now.astimezone(timezone.utc).date()

    def before(days: int):
        return today - timedelta(days=days)

    with db.connect() as conn:
        counts = {
            "readings": conn.execute("DELETE FROM readings WHERE expires_at IS NOT NULL AND expires_at <= %s",
                                     (now,)).rowcount,
            "usage": conn.execute("DELETE FROM usage WHERE day < %s", (before(KEEP_USAGE_DAYS),)).rowcount,
            "daily_cache": conn.execute("DELETE FROM daily_cache WHERE day < %s",
                                        (before(KEEP_DAILY_CACHE_DAYS),)).rowcount,
            "daily_draws": conn.execute("DELETE FROM daily_draws WHERE user_id IS NULL AND day < %s",
                                        (before(KEEP_GUEST_DAILY_DRAWS_DAYS),)).rowcount,
            "push_subscriptions": conn.execute("DELETE FROM push_subscriptions WHERE user_id IS NULL AND active_at < %s",
                                               (now - timedelta(days=KEEP_GUEST_PUSH_DAYS),)).rowcount,
            "llm_calls": conn.execute("DELETE FROM llm_calls WHERE created_at < %s",
                                      (now - timedelta(days=KEEP_LLM_CALLS_DAYS),)).rowcount,
            "guard_events": conn.execute("DELETE FROM guard_events WHERE day < %s",
                                         (before(KEEP_GUARD_EVENTS_DAYS),)).rowcount,
            "events": conn.execute("DELETE FROM events WHERE created_at < %s",
                                   (now - timedelta(days=KEEP_EVENTS_DAYS),)).rowcount,
            "plus_waitlist": conn.execute("DELETE FROM plus_waitlist WHERE created_at < %s",
                                          (now - timedelta(days=KEEP_WAITLIST_DAYS),)).rowcount,
            "claim_tokens": conn.execute("DELETE FROM claim_tokens WHERE expires_at <= %s", (now,)).rowcount,
            "deleted_accounts": conn.execute("DELETE FROM deleted_accounts WHERE deleted_at < %s",
                                             (now - timedelta(days=KEEP_DELETED_ACCOUNTS_DAYS),)).rowcount,
            "followup_tombstones": repo.delete_old_tombstones(conn, now - timedelta(days=KEEP_TOMBSTONE_DAYS)),
        }
    log.info("cleanup: %s", counts)
    return counts


def free_stale_followups(db: Database, now: datetime) -> int:
    """Delete unanswered follow-ups older than the stream claim window, across all readings, and give the paid
    ones their reading back. DELETE ... RETURNING makes the refund happen once even next to the route's cleanup."""
    with db.connect() as conn:
        rows = repo.delete_all_stale_followups(conn, now - repo.STREAM_CLAIM_STALE)
        for row in rows:
            if row["paid_day"] is not None:  # back to whoever paid: the account if the reading has one
                limits.give_back_slot(conn, limits.owner_quota(row).subject, row["paid_day"])
    if rows:
        log.info("cleanup: freed %d stale follow-ups", len(rows))
    return len(rows)


async def migrate_until_done(db: Database, migrations_dir, retry_s: float = MIGRATE_RETRY_S) -> list[str]:
    while True:
        try:
            return await asyncio.to_thread(migrate, db, migrations_dir)
        except DatabaseUnavailable as exc:
            log.error("migrations waiting for the database: %s", exc)
            await asyncio.sleep(retry_s)
        except Exception:  # not a connection problem (bad DSN, no rights, broken SQL): say why, keep trying
            log.exception("migrations failed with an unexpected error, retrying in %.0f s", retry_s)
            await asyncio.sleep(retry_s)


async def cleanup_loop(db: Database, interval_s: float, clock) -> None:
    while True:
        now = clock()
        # separate tries: one failing step skips nothing else; the rollup first, while llm_calls still has the days
        for step in (rollup_daily, delete_expired, free_stale_followups):
            try:
                await asyncio.to_thread(step, db, now)
            except Exception:  # a failed cleanup must not stop the loop or the API
                log.exception("cleanup step %s failed", step.__name__)
        await asyncio.sleep(interval_s)


async def _logged(name: str, job) -> None:
    """м-п1: a job that dies says so at once; gather alone would report it only after every other job ended, and
    the cleanup never ends. Cancellation (shutdown) passes through."""
    try:
        await job
    except Exception:
        log.exception("background job %s stopped", name)


async def run_background(ctx, migrate_retry_s: float = MIGRATE_RETRY_S) -> None:
    settings = ctx.settings
    if settings.run_migrations:
        await migrate_until_done(ctx.db, settings.migrations_dir, migrate_retry_s)
    jobs = [("cleanup", cleanup_loop(ctx.db, settings.cleanup_interval_s, ctx.clock))]
    if settings.daily_job_interval_s > 0:
        jobs.append(("daily", daily_loop(ctx, settings.daily_job_interval_s)))
    if getattr(ctx, "vapid", None) is not None and settings.push_job_interval_s > 0:  # stage 8.1: keys set
        jobs.append(("push", push_loop(ctx, settings.push_job_interval_s)))
    await asyncio.gather(*(_logged(name, job) for name, job in jobs))  # one crashing job does not stop the other
