// The diary's Insights (stage 8.2, spec 2026-11-28 §3) and "Earlier on this topic" (§2): the tab's address, its
// requests — GET /api/insights and the month summary's stream POST /api/insights/summary (the reader's SSE client,
// lib/api.ts streamEvents) — and the pure helpers the screen draws from. A mark goes through the diary's own
// PATCH /api/diary/{id} (accountApi.patchEntry); nothing here sends a mark, a note or a text to an event.
import type { DictKey } from '../i18n';
import { callJson, streamEvents, withQuery, type ApiResult, type FetchFn, type StreamEnd } from './api';
import type { DiaryItem, Outcome } from './accountApi';
import { pagePath } from './routes';
import { STREAM_IDLE_MS, type SseEvent } from './sse';
import type { Kind, Lang } from './types';

export const INSIGHTS_TAB = 'insights';
export const OUTCOMES: readonly Outcome[] = ['yes', 'partly', 'no'];
export const SUITS = ['major', 'cups', 'pentacles', 'swords', 'wands'] as const;
export type Suit = (typeof SUITS)[number];

/** The diary's Insights tab. */
export function insightsHref(lang: Lang): string {
  return `${pagePath('diary', lang)}?tab=${INSIGHTS_TAB}`;
}

export interface OutcomeCounts {
  marked: number;
  yes: number;
  partly: number;
  no: number;
}

export interface TopicOutcomes extends OutcomeCounts {
  topic: string;
}

export interface MonthCards {
  readings: number;
  daily: number;
  total: number;
  reversed: number;
  top: Array<{ card_id: string; name: string; count: number }>;
  suits: Record<Suit, number>;
}

export type SummaryState = 'locked' | 'written' | 'too_few' | 'too_early' | 'writing' | 'used_up' | 'ready';

export interface Insights {
  today: string;
  month: string;
  months: string[]; // the free months, oldest first
  locked: boolean;
  outcomes: OutcomeCounts & { by_topic: TopicOutcomes[] };
  waiting: DiaryItem[];
  cards: MonthCards | null;
  summary: { state: SummaryState; opens_on: string | null; text: string | null; lang: Lang | null; created_at: string | null };
}

export interface InsightsApi {
  insights(lang: Lang, month: string | undefined, tz: string | undefined): Promise<ApiResult<Insights>>;
  /** The month's summary as a stream; a refusal (409 state, 503, 401…) ends as { type: 'error' } with its body. */
  writeSummary(lang: Lang, month: string, tz: string | undefined, onEvent: (event: SseEvent) => void,
    signal?: AbortSignal): Promise<StreamEnd>;
}

export function createInsightsApi(fetchFn: FetchFn, idleMs = STREAM_IDLE_MS): InsightsApi {
  return {
    insights: (lang, month, tz) => callJson(fetchFn, withQuery('/api/insights', { lang, month, tz })),
    writeSummary: (lang, month, tz, onEvent, signal) =>
      streamEvents(fetchFn, idleMs, withQuery('/api/insights/summary', { lang, month, tz }), { method: 'POST', signal }, onEvent),
  };
}

/** Whole percentages of `counts` that add up to 100 (largest remainder), for the bars; all zero when nothing. */
export function shares<K extends string>(counts: Record<K, number>, order: readonly K[]): Record<K, number> {
  const total = order.reduce((sum, key) => sum + counts[key], 0);
  const out = Object.fromEntries(order.map((key) => [key, 0])) as Record<K, number>;
  if (total === 0) return out;
  const exact = order.map((key) => ({ key, value: (counts[key] * 100) / total }));
  for (const { key, value } of exact) out[key] = Math.floor(value);
  let left = 100 - order.reduce((sum, key) => sum + out[key], 0);
  for (const { key } of [...exact].sort((a, b) => (b.value % 1) - (a.value % 1))) {
    if (left-- <= 0) break;
    out[key] += 1;
  }
  return out;
}

/** How an earlier reading is named (spec §2: «One card», «Three cards», «Yes or no»). */
export function earlierKindKey(kind: Kind): DictKey {
  if (kind === 'celtic_cross') return 'kindCeltic'; // stage 8.3
  if (kind === 'three') return 'diaryKindThree';
  if (kind === 'yes_no') return 'kindYesNo';
  return 'fmtOneCard';
}

export const TOPIC_KEYS: Record<string, DictKey> = {
  love: 'navLove', work: 'topicWork', self: 'topicSelf', decision: 'topicDecision', general: 'topicGeneral',
};

export const SUIT_KEYS: Record<Suit, DictKey> = {
  major: 'suitMajor', cups: 'suitCups', pentacles: 'suitPentacles', swords: 'suitSwords', wands: 'suitWands',
};

/** The summary as the screen shows it while it streams and after (stage 8.2 §3.3). */
export interface SummaryText {
  status: 'streaming' | 'saved' | 'failed';
  text: string;
  replay: boolean;
  /** The API says the month has no attempts left: the button is not shown again (M4). */
  usedUp?: boolean;
}

export const NEW_SUMMARY: SummaryText = { status: 'streaming', text: '', replay: false };

/** meta opens the text (a replayed one too); text adds; replace (the gender rewrite) takes the whole text; fallback
 * clears it — the summary was not kept and the month stays open; done says whether it was saved. */
export function applySummaryEvent(summary: SummaryText, event: SseEvent): SummaryText {
  const data = (event.data && typeof event.data === 'object' ? event.data : {}) as Record<string, unknown>;
  switch (event.event) {
    case 'meta':
      return { status: 'streaming', text: '', replay: data.replay === true };
    case 'text':
      return typeof data.text === 'string' ? { ...summary, text: summary.text + data.text } : summary;
    case 'replace':
      return typeof data.text === 'string' ? { ...summary, text: data.text } : summary;
    case 'fallback':
    case 'error':
      return { ...summary, status: 'failed', text: '', ...(data.used_up === true ? { usedUp: true } : {}) };
    case 'done':
      return summary.status === 'failed' ? summary
        : { ...summary, status: data.saved === true ? 'saved' : 'failed', text: data.saved === true ? summary.text : '' };
    default:
      return summary;
  }
}

/** The summary's paragraphs (the model writes three, separated by blank lines). */
export function paragraphs(text: string): string[] {
  return text.split(/\n\s*\n/).map((part) => part.trim()).filter(Boolean);
}
