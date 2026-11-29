-- 011_celtic_cross: stage 8.3 (spec 2026-11-28 §5; owner decisions 61-68): the Celtic Cross, ten cards.
-- 1. readings.kind: one more kind, celtic_cross. Its ten cards go into readings.cards (jsonb, no limit on their
--    number); it never has a verdict, so readings_verdict_allowed (008) stays as it is.
-- 2. events.tool: one more tool, celtic_cross (tool_view and the funnel events of the cross page). No new event.
-- Both CHECK constraints keep every existing row (the old lists plus the new name). Every statement can run again
-- (DROP ... IF EXISTS); migrate() runs the whole file in one transaction. Until it has run, a Celtic Cross reading
-- meets the old CHECK and answers 503 (routes/readings.py: CheckViolation -> DatabaseUnavailable), never 500.
ALTER TABLE readings DROP CONSTRAINT IF EXISTS readings_kind_check;
ALTER TABLE readings ADD CONSTRAINT readings_kind_check
    CHECK (kind IN ('one', 'three', 'yes_no', 'card_page', 'celtic_cross'));

ALTER TABLE events DROP CONSTRAINT IF EXISTS events_tool_check;
ALTER TABLE events ADD CONSTRAINT events_tool_check
    CHECK (tool IN ('home', 'one_card', 'yes_no', 'love', 'daily', 'three_cards', 'celtic_cross'));
