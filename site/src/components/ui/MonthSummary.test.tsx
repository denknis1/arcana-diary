// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { sendEvent } from '../../lib/analytics';
import { createInsightsApi, type Insights } from '../../lib/insights';
import { byText, cleanup, click, mount, queryText, waitFor } from '../../lib/testing/dom';
import { brokenSseResponse, fakeFetch, jsonResponse, routeFetch, sseResponse, sseText, stalledSseResponse } from '../../lib/testing/fakes';
import { MonthSummary } from './MonthSummary';
import { InsightsView } from './InsightsView';
import { createAccountApi } from '../../lib/accountApi';

vi.mock('../../lib/analytics', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../lib/analytics')>()), sendEvent: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.mocked(sendEvent).mockClear();
});

const POST = 'POST /api/insights/summary';
const data = (summary: Partial<Insights['summary']>): Insights => ({
  today: '2026-11-20', month: '2026-10', months: ['2026-10', '2026-11'], locked: false,
  outcomes: { marked: 0, yes: 0, partly: 0, no: 0, by_topic: [] }, waiting: [], cards: null,
  summary: { state: 'ready', opens_on: null, text: null, lang: null, created_at: null, ...summary },
});
const stream = (events: Array<[string, unknown]>) => () => sseResponse(sseText(events));

function setup(post: () => Response, summary: Partial<Insights['summary']> = {}, lang: 'en' | 'es' = 'en') {
  const served = routeFetch({ [POST]: post });
  const reload = vi.fn();
  const mounted = mount(<MonthSummary lang={lang} api={createInsightsApi(served.fetch)} insights={data(summary)} reload={reload} />);
  return { served, reload, mounted };
}

describe('the month in a few lines (stage 8.2 §3.3)', () => {
  it('writes the month as a stream under the soft line, as text, and counts it once', async () => {
    const { served, mounted } = setup(stream([['meta', { month: '2026-10', replay: false }],
      ['text', { text: 'Your month <b>came</b> back.\n\n' }], ['text', { text: 'What would you trust?' }], ['done', { saved: true }]]));
    const { root } = await mounted;
    await click(byText(root, 'Write my month in a few lines', 'button'));
    await waitFor(() => byText(root, 'What would you trust?'));
    expect(byText(root, 'This reads your cards, not your future.').className).toBe('answer__soft');
    expect(Array.from(root.querySelectorAll('.summary__text p')).map((p) => p.textContent)).toEqual([
      'Your month <b>came</b> back.', 'What would you trust?']);
    expect(root.querySelector('.summary__text b')).toBeNull();
    expect(queryText(root, 'Write my month in a few lines', 'button')).toBeNull(); // never written twice
    expect(served.calls[0].url).toBe('/api/insights/summary?lang=en&month=2026-10');
    expect(vi.mocked(sendEvent).mock.calls.map(([e]) => e)).toEqual([{ name: 'summary_create', tool: null, lang: 'en', params: {} }]);
  });

  it('a summary the API did not keep is cleared and says so; the button stays', async () => {
    const { mounted } = setup(stream([['meta', {}], ['text', { text: 'Someone will call.' }], ['fallback', { reason: 'banned' }],
      ['done', { saved: false }]]));
    const { root } = await mounted;
    await click(byText(root, 'Write my month in a few lines', 'button'));
    await waitFor(() => byText(root, "We couldn't write your month this time. Please try again later."));
    expect(queryText(root, 'Someone will call.')).toBeNull();
    expect(byText(root, 'Write my month in a few lines', 'button')).toBeTruthy();
    expect(vi.mocked(sendEvent)).not.toHaveBeenCalled();
  });

  it('a stream that ends with the error event (a month the API could not write) is cleared and says so', async () => {
    const { reload, mounted } = setup(stream([['meta', {}], ['text', { text: 'Half a month.' }], ['error', { reason: 'summary_failed' }],
      ['done', { saved: false }]]));
    const { root } = await mounted;
    await click(byText(root, 'Write my month in a few lines', 'button'));
    await waitFor(() => byText(root, "We couldn't write your month this time. Please try again later."));
    expect(queryText(root, 'Half a month.')).toBeNull();
    expect(byText(root, 'Write my month in a few lines', 'button')).toBeTruthy();
    expect(reload).not.toHaveBeenCalled();
    expect(vi.mocked(sendEvent)).not.toHaveBeenCalled();
  });

  it('tells a screen reader when the month is written, with one live region, and keeps focus in the section', async () => {
    const { mounted } = setup(stream([['meta', { replay: false }], ['text', { text: 'A quiet month.' }], ['done', { saved: true }]]));
    const { root } = await mounted;
    expect(root.querySelectorAll('[role="status"]')).toHaveLength(1); // mounted before anything is written
    const button = byText(root, 'Write my month in a few lines', 'button');
    button.focus();
    await click(button);
    await waitFor(() => byText(root, 'Your month is written.'));
    expect(root.querySelectorAll('[role="status"]')).toHaveLength(1);
    expect(root.querySelector('[role="status"]')!.textContent).toBe('Your month is written.');
    expect(document.activeElement).toBe(root.querySelector('section.summary'));
    expect(root.querySelector('section.summary')!.getAttribute('tabindex')).toBe('-1');
  });

  it('the Spanish announcement, and a written summary shown again is not announced', async () => {
    const { mounted } = setup(stream([['meta', {}], ['text', { text: 'Un mes.' }], ['done', { saved: true }]]), {}, 'es');
    const { root } = await mounted;
    await click(byText(root, 'Escribe mi mes en pocas líneas', 'button'));
    await waitFor(() => byText(root, 'Tu mes está escrito.'));
    cleanup();
    const again = await mount(<MonthSummary lang="en" api={createInsightsApi(routeFetch({}).fetch)} reload={vi.fn()}
      insights={data({ state: 'written', text: 'October.', lang: 'en' })} />);
    expect(again.root.querySelector('[role="status"]')!.textContent).toBe('');
  });

  it('after the third paid failure the answer says the month is used up and the button does not come back (M4)', async () => {
    const { reload, mounted } = setup(stream([['meta', {}], ['text', { text: 'Half.' }], ['fallback', { reason: 'cut', used_up: true }],
      ['done', { saved: false }]]));
    const { root } = await mounted;
    await click(byText(root, 'Write my month in a few lines', 'button'));
    await waitFor(() => byText(root, "We couldn't write this month's summary. Your cards of the month stay above."));
    expect(queryText(root, 'Write my month in a few lines', 'button')).toBeNull();
    expect(queryText(root, "We couldn't write your month this time. Please try again later.")).toBeNull();
    expect(reload).not.toHaveBeenCalled();
  });

  it('a gender rewrite takes the whole text; a replay is not counted again', async () => {
    const { mounted } = setup(stream([['meta', { replay: true }], ['text', { text: 'Te sentiste cansada.' }],
      ['replace', { text: 'Sentiste cansancio.', reason: 'gender' }], ['done', { saved: true }]]), {}, 'es');
    const { root } = await mounted;
    await click(byText(root, 'Escribe mi mes en pocas líneas', 'button'));
    await waitFor(() => byText(root, 'Sentiste cansancio.'));
    expect(byText(root, 'Esto lee tus cartas, no tu futuro.')).toBeTruthy();
    expect(vi.mocked(sendEvent)).not.toHaveBeenCalled();
  });

  it('a refusal for a changed month reloads it; the budget or the database says try later', async () => {
    const changed = setup(() => jsonResponse(409, { reason: 'writing' }));
    const one = await changed.mounted;
    await click(byText(one.root, 'Write my month in a few lines', 'button'));
    await waitFor(() => expect(changed.reload).toHaveBeenCalledTimes(1));
    cleanup();
    const spent = setup(() => jsonResponse(503, { reason: 'unavailable' }));
    const two = await spent.mounted;
    await click(byText(two.root, 'Write my month in a few lines', 'button'));
    await waitFor(() => byText(two.root, "We couldn't write your month this time. Please try again later."));
    expect(spent.reload).not.toHaveBeenCalled();
  });

  it('a broken stream asks the API what became of the month', async () => {
    const { reload, mounted } = setup(() => brokenSseResponse(sseText([['meta', {}], ['text', { text: 'Half' }]])));
    const { root } = await mounted;
    await click(byText(root, 'Write my month in a few lines', 'button'));
    await waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
  });

  it('shows a written summary again, and the line of every other state', async () => {
    const written = await mount(<MonthSummary lang="en" api={createInsightsApi(routeFetch({}).fetch)} reload={vi.fn()}
      insights={data({ state: 'written', text: 'October was quiet.\n\nWhat now?', lang: 'en' })} />);
    expect(Array.from(written.root.querySelectorAll('.summary__text p')).map((p) => p.textContent)).toEqual(['October was quiet.', 'What now?']);
    expect(queryText(written.root, 'Write my month in a few lines', 'button')).toBeNull();
    written.unmount();
    const lines: Array<[Partial<Insights['summary']>, string]> = [
      [{ state: 'too_few' }, 'Your month can be written once it has 3 readings or 7 cards of the day.'],
      [{ state: 'too_early', opens_on: '2026-11-25' }, 'You can write this month from Wednesday 25 November.'],
      [{ state: 'writing' }, 'Your month is being written. Come back in a minute.'],
      [{ state: 'used_up' }, "We couldn't write this month's summary. Your cards of the month stay above."],
    ];
    for (const [summary, line] of lines) {
      const { root, unmount } = await mount(<MonthSummary lang="en" api={createInsightsApi(routeFetch({}).fetch)}
        reload={vi.fn()} insights={data(summary)} />);
      expect(byText(root, line)).toBeTruthy();
      expect(queryText(root, 'Write my month in a few lines', 'button')).toBeNull();
      unmount();
    }
  });

  it('a refusal that says the month is used up or locked reloads it (409), and a 401 asks to sign in again', async () => {
    for (const reason of ['used_up', 'locked']) {
      const { reload, mounted } = setup(() => jsonResponse(409, { reason }));
      const { root } = await mounted;
      await click(byText(root, 'Write my month in a few lines', 'button'));
      await waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
      cleanup();
    }
    const onSignedOut = vi.fn();
    const served = routeFetch({ [POST]: () => jsonResponse(401, { reason: 'sign_in' }) });
    const reload = vi.fn();
    const { root } = await mount(<MonthSummary lang="en" api={createInsightsApi(served.fetch)} insights={data({})} reload={reload}
      onSignedOut={onSignedOut} />);
    await click(byText(root, 'Write my month in a few lines', 'button'));
    await waitFor(() => expect(onSignedOut).toHaveBeenCalledTimes(1));
    expect(reload).not.toHaveBeenCalled();
  });

  it('one POST for a double press', async () => {
    const served = fakeFetch(stalledSseResponse(sseText([['meta', {}]])), stalledSseResponse());
    const { root } = await mount(<MonthSummary lang="en" api={createInsightsApi(served.fetch)} insights={data({})} reload={vi.fn()} />);
    const button = byText(root, 'Write my month in a few lines', 'button');
    await click(button);
    await click(button);
    expect(served.calls).toHaveLength(1);
  });

  it('leaving aborts the stream and nothing of the old month is reloaded', async () => {
    const served = fakeFetch(stalledSseResponse(sseText([['meta', {}], ['text', { text: 'Half' }]])));
    const reload = vi.fn();
    const { root, unmount } = await mount(<MonthSummary lang="en" api={createInsightsApi(served.fetch)} insights={data({})} reload={reload} />);
    await click(byText(root, 'Write my month in a few lines', 'button'));
    await waitFor(() => byText(root, 'Half'));
    expect(served.signals[0]!.aborted).toBe(false);
    unmount();
    expect(served.signals[0]!.aborted).toBe(true);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(reload).not.toHaveBeenCalled();
  });

  it('moving to another month aborts the stream of the first and does not bring it back', async () => {
    const signals: Array<AbortSignal | undefined> = [];
    const insights = routeFetch({
      'GET /api/insights': () => jsonResponse(200, { ...data({}), months: ['2026-10', '2026-11'], month: '2026-11' }),
      'GET /api/insights?lang=en&month=2026-10': () => jsonResponse(200, data({})),
    });
    const stalled = stalledSseResponse(sseText([['meta', {}]]));
    const fetchFn: typeof insights.fetch = (url, init) => {
      if (url.startsWith('/api/insights/summary')) {
        signals.push(init?.signal ?? undefined);
        init?.signal?.addEventListener('abort', () => undefined);
        return fakeFetch(stalled).fetch(url, init);
      }
      return insights.fetch(url, init);
    };
    const api = createInsightsApi(fetchFn);
    const { root } = await mount(<InsightsView lang="en" api={api} diary={createAccountApi(fetchFn)}
      summary={(d, reload) => <MonthSummary key={d.month} lang="en" api={api} insights={{ ...d, summary: { ...d.summary, state: 'ready' } }}
        reload={reload} />} />);
    await waitFor(() => byText(root, 'November 2026'));
    await click(byText(root, 'Write my month in a few lines', 'button'));
    await click(byText(root, 'Previous month', 'button'));
    await waitFor(() => byText(root, 'October 2026'));
    expect(signals[0]!.aborted).toBe(true);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(byText(root, 'October 2026')).toBeTruthy(); // not pulled back
    expect(insights.calls.filter((c) => c.url.startsWith('/api/insights'))).toHaveLength(2);
  });

  it('the text keeps its line breaks and the status is the one live region while it streams', async () => {
    const served = fakeFetch(stalledSseResponse(sseText([['meta', {}], ['text', { text: 'One\nTwo' }]])));
    const { root } = await mount(<MonthSummary lang="en" api={createInsightsApi(served.fetch)} insights={data({})} reload={vi.fn()} />);
    await click(byText(root, 'Write my month in a few lines', 'button'));
    await waitFor(() => byText(root, 'One\nTwo'));
    expect(root.querySelectorAll('[aria-live], [role="status"]')).toHaveLength(1);
    expect(root.querySelector('[role="status"]')!.textContent).toBe('Writing your month…');
  });
});
