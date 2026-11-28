// The month in a few lines (stage 8.2, spec 2026-11-28 §3.3) under the cards of the month in the Insights tab. The
// button shows when the API says the month is ready (3 readings or 7 cards of the day; the current month from its
// 25th, the previous one at once); the text streams as the reader's answer does (lib/api.ts streamEvents), under the
// same kind of soft line, "This reads your cards, not your future." A written summary is shown again and never
// rewritten. A summary the API did not keep clears what was shown and says it did not work this time (the month
// stays open). A broken stream asks the API again: the summary may still have been written. Everything is text.
import { useEffect, useRef, useState } from 'preact/hooks';
import { fill, t } from '../../i18n';
import { analyticsEvent, sendEvent } from '../../lib/analytics';
import { formatDay } from '../../lib/daily';
import { reasonOf } from '../../lib/errors';
import { applySummaryEvent, NEW_SUMMARY, paragraphs, type Insights, type InsightsApi, type SummaryText } from '../../lib/insights';
import type { Lang } from '../../lib/types';

interface Props {
  lang: Lang;
  api: InsightsApi;
  insights: Insights;
  tz?: string;
  reload: () => void;
  onSignedOut?: () => void;
}

const STATES = new Set(['locked', 'written', 'too_few', 'too_early', 'writing', 'used_up']);

function Text({ text }: { text: string }) {
  return <>{paragraphs(text).map((part, i) => <p key={i}>{part}</p>)}</>;
}

export function MonthSummary({ lang, api, insights, tz, reload, onSignedOut }: Props) {
  const d = t(lang);
  const [summary, setSummary] = useState<SummaryText | null>(null); // a summary being written on this screen
  const { state, opens_on: opensOn, text } = insights.summary;

  const box = useRef<HTMLElement | null>(null); // focus stays here when the button goes (it is drawn only before the text)
  const pending = useRef<AbortController | null>(null); // the stream in flight: one at a time, ended on leaving
  useEffect(() => () => pending.current?.abort(), []);

  const write = async () => {
    if (pending.current) return; // a second press while the first is being written
    const controller = new AbortController();
    pending.current = controller;
    box.current?.focus();
    let current = NEW_SUMMARY;
    setSummary(current);
    const end = await api.writeSummary(lang, insights.month, tz, (event) => {
      if (controller.signal.aborted) return;
      current = applySummaryEvent(current, event);
      setSummary(current);
    }, controller.signal);
    if (controller.signal.aborted) return; // left meanwhile: nothing of this month is drawn or reloaded any more
    pending.current = null;
    if (end.type === 'error') {
      const reason = reasonOf(end.body);
      if (reason === 'sign_in' && onSignedOut) return onSignedOut(); // 401: the session went
      if (reason && STATES.has(reason)) { // 409: the month changed meanwhile (another tab)
        setSummary(null);
        return reload();
      }
      return setSummary({ ...current, status: 'failed', text: '' }); // the budget, the database: try later
    }
    if (end.type === 'broken' || current.status === 'streaming') { // no end: ask the API what became of it
      setSummary(null);
      return reload();
    }
    if (current.status === 'saved' && !current.replay) sendEvent(analyticsEvent('summary_create', null, lang));
  };

  const shown = summary ?? (state === 'written' && text ? { status: 'saved' as const, text, replay: true } : null);
  return (
    <section class="insights__part summary" aria-labelledby="ins-summary" tabIndex={-1} ref={box}>
      <h2 id="ins-summary" class="h2">{d.summaryTitle}</h2>
      {shown && shown.status !== 'failed' ? (
        <>
          <p class="answer__soft">{d.summarySoft}</p>
          <div class="summary__text" aria-busy={shown.status === 'streaming'}><Text text={shown.text} /></div>
        </>
      ) : null}
      {/* one live region for the whole life of the section: its text changes (streaming, then done) */}
      <p class="visually-hidden" role="status">
        {summary?.status === 'streaming' ? d.summaryStreaming : summary?.status === 'saved' ? d.summaryDone : ''}
      </p>
      {shown?.status === 'failed' ? <p role="alert">{shown.usedUp ? d.summaryUsedUp : d.summaryFailed}</p> : null}
      {!shown || shown.status === 'failed' ? (
        shown?.usedUp ? null : state === 'ready' ? (
          <button type="button" class="btn btn--gold" onClick={() => void write()}>{d.summaryButton}</button>
        ) : state === 'too_few' ? <p class="small">{d.summaryTooFew}</p>
          : state === 'too_early' && opensOn ? <p class="small">{fill(d.summaryTooEarly, { date: formatDay(opensOn, lang) })}</p>
            : state === 'writing' ? (
              <>
                <p class="small">{d.summaryWriting}</p>
                <button type="button" class="btn btn--outline" onClick={reload}>{d.retry}</button>
              </>
            ) : state === 'used_up' ? <p class="small">{d.summaryUsedUp}</p> : null
      ) : null}
    </section>
  );
}
