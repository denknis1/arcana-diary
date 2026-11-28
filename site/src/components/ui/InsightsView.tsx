// The diary's Insights tab (stage 8.2, spec 2026-11-28 §3), signed in: "Did it come true?" over all time — the line,
// a bar of three parts, the topics with two marks or more, the readings waiting for a mark with their three buttons
// (the diary's own PATCH, so it is the same record as in the diary) and the honest small print; then the cards of
// the month with the calendar's two free months (the five most frequent with links to their pages, the major arcana
// and the suits as a bar with one line each, the reversed ones); then the month in a few lines (MonthSummary). A month
// stays on screen while the other loads, as in the calendar. Everything shown is text.
import type { ComponentChildren } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import { fill, t } from '../../i18n';
import type { AccountApi, DiaryItem, Outcome } from '../../lib/accountApi';
import { analyticsEvent, sendEvent } from '../../lib/analytics';
import { cardById } from '../../lib/deck';
import { afterDays, entryHref, formatDate, kindKey } from '../../lib/diary';
import { errorMessageKey, reasonOf, type ErrorKind } from '../../lib/errors';
import {
  OUTCOMES, SUIT_KEYS, SUITS, TOPIC_KEYS, shares, type Insights, type InsightsApi, type MonthCards, type OutcomeCounts,
} from '../../lib/insights';
import { monthLabel } from '../../lib/journal';
import { cardPath } from '../../lib/routes';
import type { Lang } from '../../lib/types';
import { OUTCOME_KEYS } from './DiaryList';

interface Props {
  lang: Lang;
  api: InsightsApi;
  diary: Pick<AccountApi, 'patchEntry'>;
  tz?: string;
  onSignedOut?: () => void;
  /** Stage 8.2 §3.3: the month in a few lines, drawn under the cards of the month (MonthSummary). */
  summary?: (insights: Insights, reload: () => void) => ComponentChildren;
}

type Load = 'loading' | 'ready' | 'failed';

export function Bar<K extends string>({ counts, order, label, part }: {
  counts: Record<K, number>; order: readonly K[]; label: (key: K, percent: number) => string; part: string;
}) {
  const percent = shares(counts, order);
  const text = order.filter((key) => counts[key] > 0).map((key) => label(key, percent[key])).join(', ');
  return (
    <div class="bar" role="img" aria-label={text}>
      {order.filter((key) => percent[key] > 0).map((key) => (
        <span key={key} class={`bar__part ${part}--${key}`} style={{ width: `${percent[key]}%` }} />
      ))}
    </div>
  );
}

function outcomeLine(counts: OutcomeCounts, lang: Lang): string {
  return fill(t(lang).insightsMarked, { n: counts.marked, yes: counts.yes, partly: counts.partly, no: counts.no });
}

export function InsightsView({ lang, api, diary, tz, onSignedOut, summary }: Props) {
  const d = t(lang);
  const [data, setData] = useState<Insights | null>(null);
  const [load, setLoad] = useState<Load>('loading');
  const [error, setError] = useState<ErrorKind>('other');
  const [busy, setBusy] = useState<string | null>(null); // a mark being saved: its buttons wait
  const [markError, setMarkError] = useState<ErrorKind | null>(null);
  const counted = useRef(false);
  const wanted = useRef<string | undefined>(undefined);

  const fetchMonth = async (month: string | undefined) => {
    wanted.current = month;
    setLoad('loading');
    const result = await api.insights(lang, month, tz);
    if (wanted.current !== month) return; // a later request is the month on screen (M2)
    if (result.ok) {
      wanted.current = result.data.month; // the first request asks for "the current month" without naming it
      setData(result.data);
      setLoad('ready');
      if (!counted.current) {
        counted.current = true;
        sendEvent(analyticsEvent('insights_view', null, lang, { signed_in: true }));
      }
      return;
    }
    if (result.status === 401 && reasonOf(result.body) === 'sign_in' && onSignedOut) return onSignedOut();
    setError(result.error);
    setLoad('failed');
  };

  useEffect(() => { void fetchMonth(undefined); }, []);

  // After a mark its row is gone: focus goes to the row that took its place, else to the list's heading, else the
  // section's (keyboard and screen-reader users are not left on <body>).
  const focusAt = useRef<number | null>(null);
  useEffect(() => {
    const index = focusAt.current;
    if (index === null || !data) return;
    focusAt.current = null;
    const rows = document.querySelectorAll<HTMLElement>('.insights__waiting li');
    const target = rows[index]?.querySelector<HTMLElement>('button')
      ?? document.getElementById(rows.length > 0 ? 'ins-waiting' : 'ins-outcomes');
    target?.focus();
  }, [data]);

  if (!data) {
    if (load === 'loading') return <section class="insights" aria-busy="true" />;
    return (
      <section class="insights">
        <p role="alert">{d[errorMessageKey(error)]}</p>
        <button type="button" class="btn btn--outline" onClick={() => void fetchMonth(wanted.current)}>{d.retry}</button>
      </section>
    );
  }

  const mark = async (item: DiaryItem, outcome: Outcome) => {
    if (busy) return;
    setBusy(item.id);
    setMarkError(null);
    const result = await diary.patchEntry(item.id, { outcome });
    setBusy(null);
    if (!result.ok) {
      if (result.status === 401 && reasonOf(result.body) === 'sign_in' && onSignedOut) return onSignedOut();
      setMarkError(result.error);
      return;
    }
    // the diary's own event for a first mark (docs/design/analytics-events.md): only when and what, never the reading
    sendEvent(analyticsEvent('outcome_answered', null, lang, { after_days: afterDays(item.created_at, new Date()), answer: outcome }));
    if (wanted.current !== data.month) return; // the person moved to another month meanwhile (M2)
    focusAt.current = data.waiting.findIndex((row) => row.id === item.id);
    setData((now) => (now && now.month === data.month ? { ...now, waiting: now.waiting.filter((row) => row.id !== item.id) } : now)); // gone even if the reload fails
    void fetchMonth(data.month); // the line, the bar and the list as the API counts them now
  };

  const go = (month: string) => {
    if (load === 'loading' || month === data.month) return;
    void fetchMonth(month);
  };

  const { outcomes } = data;
  const [oldest, newest] = [data.months[0], data.months[data.months.length - 1]];
  const outcomeLabel = (key: Outcome, percent: number) => `${d[OUTCOME_KEYS[key]]} ${percent}%`;

  return (
    <div class={load === 'loading' ? 'insights insights--loading' : 'insights'} aria-busy={load === 'loading'}>
      <section class="insights__part" aria-labelledby="ins-outcomes">
        <h2 id="ins-outcomes" class="h2" tabIndex={-1}>{d.entryOutcomeQuestion}</h2>
        {outcomes.marked > 0 ? (
          <>
            <p>{outcomeLine(outcomes, lang)}</p>
            <Bar counts={outcomes} order={OUTCOMES} label={outcomeLabel} part="bar__outcome" />
          </>
        ) : <p class="small">{d.insightsNoMarks}</p>}
        {outcomes.by_topic.length > 0 ? (
          <>
            <h3>{d.insightsByTopic}</h3>
            <ul class="insights__topics">
              {outcomes.by_topic.map((row) => (
                <li key={row.topic}>{TOPIC_KEYS[row.topic] ? d[TOPIC_KEYS[row.topic]] : row.topic} — {outcomeLine(row, lang)}</li>
              ))}
            </ul>
          </>
        ) : null}
        {data.waiting.length > 0 ? (
          <>
            <h3 id="ins-waiting" tabIndex={-1}>{d.insightsWaiting}</h3>
            <ul class="insights__waiting">
              {data.waiting.map((item) => (
                <li key={item.id}>
                  <a href={entryHref(lang, item.id)}>
                    {formatDate(item.created_at, lang)} · {d[kindKey(item.kind, item.topic)]}
                    {item.question ? ` · ${item.question}` : ''}
                  </a>
                  <div class="chips" role="group" aria-label={`${d.entryOutcomeQuestion} ${formatDate(item.created_at, lang)}`}>
                    {OUTCOMES.map((value) => (
                      <button key={value} type="button" class="chip chip--day" aria-disabled={busy !== null}
                        onClick={() => void mark(item, value)}>{d[OUTCOME_KEYS[value]]}</button>
                    ))}
                  </div>
                </li>
              ))}
            </ul>
            {markError ? <p role="alert">{d[errorMessageKey(markError)]}</p> : null}
          </>
        ) : null}
        <p class="small">{d.insightsDisclaimer}</p>
      </section>

      <section class="insights__part" aria-labelledby="ins-cards">
        <h2 id="ins-cards" class="h2">{d.insightsCardsTitle}</h2>
        <div class="cal__nav">
          <button type="button" class="btn btn--text" aria-disabled={data.month === oldest} onClick={() => go(oldest)}>{d.calendarPrev}</button>
          <h3 aria-live="polite">{monthLabel(data.month, lang)}</h3>
          <button type="button" class="btn btn--text" aria-disabled={data.month === newest} onClick={() => go(newest)}>{d.calendarNext}</button>
        </div>
        {data.locked ? <p>{d.calendarLocked}</p> : data.cards && data.cards.total > 0 ? (
          <MonthCardsView cards={data.cards} lang={lang} />
        ) : <p class="small">{d.calendarEmpty}</p>}
        {load === 'failed' ? (
          <div>
            <p role="alert">{d[errorMessageKey(error)]}</p>
            <button type="button" class="btn btn--outline" onClick={() => void fetchMonth(wanted.current)}>{d.retry}</button>
          </div>
        ) : null}
      </section>
      {summary && !data.locked ? summary(data, () => void fetchMonth(data.month)) : null}
    </div>
  );
}

function MonthCardsView({ cards, lang }: { cards: MonthCards; lang: Lang }) {
  const d = t(lang);
  const suitLabel = (key: (typeof SUITS)[number], percent: number) => `${d[SUIT_KEYS[key]].split(' — ')[0]} ${percent}%`;
  return (
    <>
      <ol class="insights__top">
        {cards.top.map((item) => {
          const card = cardById(item.card_id);
          return (
            <li key={item.card_id}>
              {card ? <a href={cardPath(card, lang)}>{item.name}</a> : item.name} ×{item.count}
            </li>
          );
        })}
      </ol>
      <h3>{d.insightsSuits}</h3>
      <Bar counts={cards.suits} order={SUITS} label={suitLabel} part="bar__suit" />
      <ul class="insights__suits">
        {SUITS.map((suit) => <li key={suit}>{d[SUIT_KEYS[suit]]}: {cards.suits[suit]}</li>)}
      </ul>
      <p>{fill(d.insightsReversed, { n: cards.reversed, m: cards.total })}</p>
    </>
  );
}
