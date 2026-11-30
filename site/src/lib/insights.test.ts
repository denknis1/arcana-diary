import { describe, expect, it } from 'vitest';
import { analyticsEvent } from './analytics';
import {
  applySummaryEvent, createInsightsApi, earlierKindKey, insightsHref, NEW_SUMMARY, paragraphs, shares, SUITS,
  type SummaryText,
} from './insights';
import { jsonResponse, routeFetch, sseResponse, sseText } from './testing/fakes';
import type { SseEvent } from './sse';

const run = (events: SseEvent[], from: SummaryText = NEW_SUMMARY) => events.reduce(applySummaryEvent, from);

describe('the Insights tab and its requests (stage 8.2 §3)', () => {
  it('is the third tab of the diary', () => {
    expect(insightsHref('en')).toBe('/diary?tab=insights');
    expect(insightsHref('es')).toBe('/es/diario?tab=insights');
  });

  it('asks for a month with its time zone, and posts the summary as a stream', async () => {
    const served = routeFetch({
      'GET /api/insights?lang=es&month=2026-10&tz=America%2FMexico_City': () => jsonResponse(200, { month: '2026-10' }),
      'POST /api/insights/summary?lang=en&month=2026-10': () => sseResponse(sseText([
        ['meta', { month: '2026-10', replay: false }], ['text', { text: 'Your month.' }], ['done', { saved: true }]])),
    });
    const api = createInsightsApi(served.fetch);
    const got = await api.insights('es', '2026-10', 'America/Mexico_City');
    expect(got.ok && got.data.month).toBe('2026-10');
    const events: SseEvent[] = [];
    const end = await api.writeSummary('en', '2026-10', undefined, (event) => events.push(event));
    expect(end).toEqual({ type: 'ended' });
    expect(run(events)).toEqual({ status: 'saved', text: 'Your month.', replay: false });
    expect(served.calls.at(-1)!.headers.accept).toBe('text/event-stream');
  });

  it('a refusal of the summary is a JSON error with its reason', async () => {
    const served = routeFetch({ 'POST /api/insights/summary?lang=en&month=2026-11': () => jsonResponse(409, { reason: 'too_early' }) });
    const end = await createInsightsApi(served.fetch).writeSummary('en', '2026-11', undefined, () => {});
    expect(end.type === 'error' && end.body).toEqual({ reason: 'too_early' });
  });
});

describe('the summary while it streams (stage 8.2 §3.3)', () => {
  it('a gender rewrite replaces the whole text; a replay is marked', () => {
    expect(run([{ event: 'meta', data: { replay: true } }, { event: 'text', data: { text: 'A' } },
      { event: 'replace', data: { text: 'B', reason: 'gender' } }, { event: 'done', data: { saved: true } }]))
      .toEqual({ status: 'saved', text: 'B', replay: true });
  });

  it('a summary that was not kept clears what was shown', () => {
    for (const end of [{ event: 'fallback', data: { reason: 'banned' } }, { event: 'error', data: { reason: 'db' } }]) {
      expect(run([{ event: 'meta', data: {} }, { event: 'text', data: { text: 'Will happen.' } }, end,
        { event: 'done', data: { saved: false } }])).toEqual({ status: 'failed', text: '', replay: false });
    }
    expect(run([{ event: 'text', data: { text: 'Cut' } }, { event: 'done', data: { saved: false } }]).status).toBe('failed');
  });

  it('splits the text into its paragraphs', () => {
    expect(paragraphs('One.\n\nTwo.\n \nThree.\n')).toEqual(['One.', 'Two.', 'Three.']);
  });
});

describe('the bars and labels', () => {
  it('shares add up to 100 by the largest remainder; nothing gives zeros', () => {
    expect(shares({ yes: 1, partly: 1, no: 1 }, ['yes', 'partly', 'no'])).toEqual({ yes: 34, partly: 33, no: 33 });
    expect(shares({ major: 3, cups: 2, pentacles: 1, swords: 1, wands: 1 }, SUITS))
      .toEqual({ major: 38, cups: 25, pentacles: 13, swords: 12, wands: 12 });
    expect(shares({ yes: 0, partly: 0, no: 0 }, ['yes', 'partly', 'no'])).toEqual({ yes: 0, partly: 0, no: 0 });
  });

  it('names a reading by its kind as the spec does', () => {
    expect([earlierKindKey('one'), earlierKindKey('card_page'), earlierKindKey('three'), earlierKindKey('yes_no')])
      .toEqual(['fmtOneCard', 'fmtOneCard', 'diaryKindThree', 'kindYesNo']);
    expect(earlierKindKey('celtic_cross')).toBe('kindCeltic'); // stage 8.3
  });

  it('the two events carry no tool, and the summary event no text', () => {
    expect(analyticsEvent('insights_view', null, 'en', { signed_in: true })).toEqual(
      { name: 'insights_view', tool: null, lang: 'en', params: { signed_in: true } });
    expect(analyticsEvent('summary_create', null, 'es')).toEqual({ name: 'summary_create', tool: null, lang: 'es', params: {} });
  });

  it('the two earlier-block events carry the tool and no params', () => {
    expect(analyticsEvent('earlier_open', 'love', 'en')).toEqual({ name: 'earlier_open', tool: 'love', lang: 'en', params: {} });
    expect(analyticsEvent('earlier_signin_click', 'love', 'es')).toEqual({ name: 'earlier_signin_click', tool: 'love', lang: 'es', params: {} });
  });
});
