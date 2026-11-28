-- 010_month_summaries: stage 8.2 (spec 2026-11-28 §3.3, §5; owner decisions 57-60): the month in a few lines.
-- 1. month_summaries: one summary per account and month (the primary key is the spec's unique (user_id, month)).
--    A row is made when the first generation starts (started_at, attempts 1) and keeps text NULL until the model's
--    text has passed the checks; a failed generation only clears started_at, so it does not use the month's
--    summary. attempts: generations started for this month (at most SUMMARY_ATTEMPTS, app/config.py), so a month
--    whose summary keeps failing cannot call the model without end. month: the first day of the person's local
--    month. lang: the language the summary was written in. Never a mark, a note or a reader's answer.
--    Row level security on, no policies; migrate() revokes the browser roles (APP_TABLES).
-- 2. llm_calls: the summary call is logged as purpose 'summary' (it counts toward DAILY_BUDGET_USD like any call).
-- 3. events: four more event names (spec §5 "События" and the owner's earlier_open, earlier_signin_click).
-- Every statement can run again (IF EXISTS / IF NOT EXISTS); migrate() runs the whole file in one transaction.
-- Until it has run, the new routes meet a missing table and answer 503 (db.py), never 500; the old code never
-- touches the new table. The two CHECK constraints keep every existing row (the old lists plus the new names).
CREATE TABLE IF NOT EXISTS month_summaries (
    user_id        uuid NOT NULL,
    month          date NOT NULL CHECK (extract(day FROM month) = 1),
    lang           text NOT NULL CHECK (lang IN ('en', 'es')),
    text           text CHECK (char_length(text) <= 4000),
    model          text,
    prompt_version text,
    attempts       smallint NOT NULL DEFAULT 1 CHECK (attempts BETWEEN 0 AND 3), -- 3 = config.SUMMARY_ATTEMPTS; 0: an unpaid attempt given back
    started_at     timestamptz,
    created_at     timestamptz,
    CONSTRAINT month_summaries_pkey PRIMARY KEY (user_id, month),
    CONSTRAINT month_summaries_written CHECK ((text IS NULL) = (created_at IS NULL))
);
ALTER TABLE month_summaries ENABLE ROW LEVEL SECURITY;

ALTER TABLE llm_calls DROP CONSTRAINT IF EXISTS llm_calls_purpose_check;
ALTER TABLE llm_calls ADD CONSTRAINT llm_calls_purpose_check
    CHECK (purpose IN ('reader', 'followup', 'daily', 'guard', 'rewrite', 'summary'));

ALTER TABLE events DROP CONSTRAINT IF EXISTS events_name_check;
ALTER TABLE events ADD CONSTRAINT events_name_check
    CHECK (name IN ('tool_view', 'draw_click', 'night_open', 'cards_revealed', 'reading_shown', 'save_click',
                    'signup_done', 'more_about_cards', 'outcome_answered', 'plus_view', 'remind_click',
                    'daily_felt', 'daily_calendar_view', 'push_enabled', 'push_click',
                    'insights_view', 'summary_create', 'earlier_open', 'earlier_signin_click'));
