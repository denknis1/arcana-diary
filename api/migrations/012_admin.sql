-- 012_admin: stage 8.4 (spec 2026-12-01 §5; owner decisions 81-88): the owner's admin page.
-- 1. fixed_costs: the fixed costs the owner types into the admin form (name, USD a month, from which day, to which
--    day); PUT /api/admin/costs replaces the whole list in one transaction. position keeps the form's order.
-- 2. admin_settings: small owner settings by key; for now one row, ai_budget_usd_month (a JSON number).
-- 3. llm_daily, readings_daily: daily totals that outlive llm_calls (90 days) and guest readings (7 days). No
--    reading id, account, device or text: a row is a day and a few labels with counts. Kept without a term. The
--    cleanup recomputes the last 3 finished UTC days every run (housekeeping.rollup_daily); this file fills every
--    finished day that is in llm_calls and readings now. answer_shown NULL is stored as 'none'.
-- As for every other table: row level security on, no policies, the browser roles get no rights (migrate() revokes
-- them, db.APP_TABLES). Every statement can run again (IF NOT EXISTS, ON CONFLICT DO NOTHING); migrate() runs the
-- whole file in one transaction. llm_calls_created_idx exists since 001: IF NOT EXISTS leaves it as it is.
CREATE TABLE IF NOT EXISTS fixed_costs (
    id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name      text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 60),
    usd_month numeric(12, 2) NOT NULL CHECK (usd_month >= 0),
    from_day  date NOT NULL,
    to_day    date,
    position  smallint NOT NULL,
    CONSTRAINT fixed_costs_dates CHECK (to_day IS NULL OR to_day >= from_day)
);
ALTER TABLE fixed_costs ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS admin_settings (
    key   text PRIMARY KEY,
    value jsonb NOT NULL
);
ALTER TABLE admin_settings ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS llm_daily (
    day        date NOT NULL,
    purpose    text NOT NULL,
    model      text NOT NULL,
    calls      integer NOT NULL,
    tokens_in  bigint NOT NULL,
    tokens_out bigint NOT NULL,
    cost_usd   numeric(14, 6) NOT NULL,
    PRIMARY KEY (day, purpose, model)
);
ALTER TABLE llm_daily ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS readings_daily (
    day          date NOT NULL,
    lang         text NOT NULL,
    kind         text NOT NULL,
    answer_shown text NOT NULL,
    n            integer NOT NULL,
    PRIMARY KEY (day, lang, kind, answer_shown)
);
ALTER TABLE readings_daily ENABLE ROW LEVEL SECURITY;

CREATE INDEX IF NOT EXISTS llm_calls_created_idx ON llm_calls (created_at);

INSERT INTO llm_daily (day, purpose, model, calls, tokens_in, tokens_out, cost_usd)
SELECT (created_at AT TIME ZONE 'UTC')::date, purpose, model, count(*), coalesce(sum(tokens_in), 0),
       coalesce(sum(tokens_out), 0), coalesce(sum(cost_usd), 0)
FROM llm_calls
WHERE (created_at AT TIME ZONE 'UTC')::date < (now() AT TIME ZONE 'UTC')::date
GROUP BY 1, 2, 3
ON CONFLICT DO NOTHING;

INSERT INTO readings_daily (day, lang, kind, answer_shown, n)
SELECT (created_at AT TIME ZONE 'UTC')::date, lang, kind, coalesce(answer_shown, 'none'), count(*)
FROM readings
WHERE (created_at AT TIME ZONE 'UTC')::date < (now() AT TIME ZONE 'UTC')::date
GROUP BY 1, 2, 3, 4
ON CONFLICT DO NOTHING;
