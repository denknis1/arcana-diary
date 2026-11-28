// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createAccountApi } from '../../lib/accountApi';
import { sendEvent } from '../../lib/analytics';
import { createInsightsApi } from '../../lib/insights';
import { byText, cleanup, click, mount, queryText, waitFor } from '../../lib/testing/dom';
import { jsonResponse, routeFetch } from '../../lib/testing/fakes';
import { InsightsView } from './InsightsView';

vi.mock('../../lib/analytics', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../lib/analytics')>()), sendEvent: vi.fn(),
}));

// A fixed clock: `after_days` and the dates do not depend on the day the tests run (Date only; timers stay real).
const NOW = new Date('2026-11-09T12:00:00Z');
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  cleanup();
  vi.mocked(sendEvent).mockClear();
});

const WAITING = {
  id: '7c8d0000-0000-4000-8000-000000000001', created_at: '2026-11-02T12:00:00Z', lang: 'en',
  kind: 'three', topic: 'love', question: 'How can I <b>open</b> up?', headline: 'Soft.', answer_shown: 'model',
  cards: [], outcome: null, has_note: false, followups: 0,
};
const insights = (extra: Record<string, unknown> = {}) => ({
  today: '2026-11-20', month: '2026-11', months: ['2026-10', '2026-11'], locked: false,
  outcomes: { marked: 4, yes: 2, partly: 1, no: 1, by_topic: [{ topic: 'love', marked: 3, yes: 2, partly: 0, no: 1 }] },
  waiting: [WAITING],
  cards: { readings: 2, daily: 5, total: 11, reversed: 3,
    top: [{ card_id: 'major-18-moon', name: 'The Moon', count: 3 }, { card_id: 'cups-02-two', name: 'Two of Cups', count: 2 }],
    suits: { major: 5, cups: 3, pentacles: 1, swords: 1, wands: 1 } },
  summary: { state: 'too_early', opens_on: '2026-11-25', text: null, lang: null, created_at: null },
  ...extra,
});

function setup(routes: Parameters<typeof routeFetch>[0]) {
  const served = routeFetch(routes);
  return { served, api: createInsightsApi(served.fetch), diary: createAccountApi(served.fetch) };
}

describe('the Insights tab (stage 8.2 §3)', () => {
  it('shows "did it come true?" over all time with its bar, the topics and the honest small print', async () => {
    const { api, diary } = setup({ 'GET /api/insights': () => jsonResponse(200, insights()) });
    const { root } = await mount(<InsightsView lang="en" api={api} diary={diary} />);
    await waitFor(() => byText(root, 'Cards of the month'));
    expect(byText(root, 'Of 4 marked readings: came true 2 · partly 1 · no 1')).toBeTruthy();
    const bar = root.querySelector('.bar')!;
    expect(bar.getAttribute('role')).toBe('img');
    expect(bar.getAttribute('aria-label')).toBe('Came true 50%, Partly 25%, No 25%');
    expect(Array.from(bar.querySelectorAll<HTMLElement>('.bar__part')).map((p) => p.style.width)).toEqual(['50%', '25%', '25%']);
    expect(root.querySelector('.insights__topics')!.textContent).toBe('Love — Of 3 marked readings: came true 2 · partly 0 · no 1');
    expect(byText(root, "This is your own record, not a measure of the cards' accuracy.")).toBeTruthy();
    expect(vi.mocked(sendEvent).mock.calls.map(([e]) => e)).toEqual([
      { name: 'insights_view', tool: null, lang: 'en', params: { signed_in: true } }]);
  });

  it("marks a waiting reading with the diary's own PATCH, counts the answer and reloads the month", async () => {
    let marked = false;
    const { api, diary, served } = setup({
      'GET /api/insights': () => jsonResponse(200, marked ? insights({ waiting: [] }) : insights()),
      [`PATCH /api/diary/${WAITING.id}`]: () => { marked = true; return jsonResponse(200, { id: WAITING.id, outcome: 'partly', note: null }); },
    });
    const { root } = await mount(<InsightsView lang="en" api={api} diary={diary} />);
    await waitFor(() => byText(root, 'Waiting for your mark'));
    const link = root.querySelector<HTMLAnchorElement>('.insights__waiting a')!;
    expect(link.getAttribute('href')).toBe(`/diary?r=${WAITING.id}`);
    expect(link.textContent).toBe('2 November 2026 · Love · How can I <b>open</b> up?'); // text, never HTML
    expect(link.querySelector('b')).toBeNull();
    await click(byText(root.querySelector('.insights__waiting')!, 'Partly', 'button'));
    await waitFor(() => expect(queryText(root, 'Waiting for your mark')).toBeNull());
    expect(served.calls.find((c) => c.method === 'PATCH')!.body).toEqual({ outcome: 'partly' });
    expect(vi.mocked(sendEvent)).toHaveBeenCalledWith({ name: 'outcome_answered', tool: null, lang: 'en',
      params: { after_days: 7, answer: 'partly' } });
  });

  it('shows the cards of the month: the top cards with their pages, the suits and the reversed ones', async () => {
    const { api, diary } = setup({ 'GET /api/insights': () => jsonResponse(200, insights()) });
    const { root } = await mount(<InsightsView lang="en" api={api} diary={diary} />);
    await waitFor(() => byText(root, 'November 2026'));
    const top = Array.from(root.querySelectorAll('.insights__top li')).map((li) => [li.querySelector('a')!.getAttribute('href'), li.textContent]);
    expect(top).toEqual([['/cards/the-moon', 'The Moon ×3'], ['/cards/two-of-cups', 'Two of Cups ×2']]);
    expect(Array.from(root.querySelectorAll('.insights__suits li')).map((li) => li.textContent)).toEqual([
      'Major arcana — the big themes: 5', 'Cups — feelings and relationships: 3', 'Pentacles — money, work, body: 1',
      'Swords — thoughts and conflicts: 1', 'Wands — energy and plans: 1']);
    expect(root.querySelectorAll('.bar')[1].getAttribute('aria-label')).toBe(
      'Major arcana 46%, Cups 27%, Pentacles 9%, Swords 9%, Wands 9%');
    expect(byText(root, '3 of 11 cards came reversed')).toBeTruthy();
  });

  it('moves to the previous month and no further', async () => {
    const { api, diary, served } = setup({
      'GET /api/insights': () => jsonResponse(200, insights()),
      'GET /api/insights?lang=en&month=2026-10': () => jsonResponse(200, insights({ month: '2026-10', cards: { readings: 0,
        daily: 0, total: 0, reversed: 0, top: [], suits: { major: 0, cups: 0, pentacles: 0, swords: 0, wands: 0 } } })),
    });
    const { root } = await mount(<InsightsView lang="en" api={api} diary={diary} />);
    await waitFor(() => byText(root, 'November 2026'));
    await click(byText(root, 'Previous month', 'button'));
    await waitFor(() => byText(root, 'October 2026'));
    expect(byText(root, 'No cards this month yet.')).toBeTruthy();
    await click(byText(root, 'Previous month', 'button'));
    expect(served.calls.filter((c) => c.url.startsWith('/api/insights'))).toHaveLength(2);
  });

  it('a diary without marks says how marking works; a locked month says it is kept', async () => {
    const { api, diary } = setup({ 'GET /api/insights': () => jsonResponse(200, insights({
      outcomes: { marked: 0, yes: 0, partly: 0, no: 0, by_topic: [] }, waiting: [], locked: true, cards: null,
      summary: { state: 'locked', opens_on: null, text: null, lang: null, created_at: null } })) });
    const { root } = await mount(<InsightsView lang="en" api={api} diary={diary} />);
    await waitFor(() => byText(root, 'Older months are kept and will open with Plus.'));
    expect(byText(root, 'No marked readings yet. A week after a reading, you can mark whether it came true.')).toBeTruthy();
    expect(root.querySelector('.bar')).toBeNull();
  });

  it('a session that went asks to sign in again; another error offers "Try again"', async () => {
    const onSignedOut = vi.fn();
    const gone = setup({ 'GET /api/insights': () => jsonResponse(401, { reason: 'sign_in' }) });
    await mount(<InsightsView lang="en" api={gone.api} diary={gone.diary} onSignedOut={onSignedOut} />);
    await waitFor(() => expect(onSignedOut).toHaveBeenCalledTimes(1));
    cleanup();
    const down = setup({ 'GET /api/insights': () => jsonResponse(503, { reason: 'db' }) });
    const { root } = await mount(<InsightsView lang="es" api={down.api} diary={down.diary} />);
    await waitFor(() => byText(root, 'Intentar de nuevo', 'button'));
  });

  const SECOND = { ...WAITING, id: '7c8d0000-0000-4000-8000-000000000002', question: 'Second?' };
  const PATCH_1 = `PATCH /api/diary/${WAITING.id}`;

  it('a failed mark keeps the item and says the existing error; nothing is counted or reloaded', async () => {
    const { api, diary, served } = setup({
      'GET /api/insights': () => jsonResponse(200, insights()),
      [PATCH_1]: () => jsonResponse(500, { reason: 'db' }),
    });
    const { root } = await mount(<InsightsView lang="en" api={api} diary={diary} />);
    await waitFor(() => byText(root, 'Waiting for your mark'));
    await click(byText(root.querySelector('.insights__waiting')!, 'No', 'button'));
    await waitFor(() => root.querySelector('[role="alert"]'));
    expect(root.querySelector('[role="alert"]')!.textContent).toBeTruthy();
    expect(root.querySelectorAll('.insights__waiting li')).toHaveLength(1);
    expect(served.calls.filter((c) => c.url.startsWith('/api/insights'))).toHaveLength(1);
    expect(vi.mocked(sendEvent).mock.calls.map(([e]) => e.name)).not.toContain('outcome_answered');
  });

  it('a mark while the session is gone asks to sign in again', async () => {
    const onSignedOut = vi.fn();
    const { api, diary } = setup({
      'GET /api/insights': () => jsonResponse(200, insights()),
      [PATCH_1]: () => jsonResponse(401, { reason: 'sign_in' }),
    });
    const { root } = await mount(<InsightsView lang="en" api={api} diary={diary} onSignedOut={onSignedOut} />);
    await waitFor(() => byText(root, 'Waiting for your mark'));
    await click(byText(root.querySelector('.insights__waiting')!, 'Partly', 'button'));
    await waitFor(() => expect(onSignedOut).toHaveBeenCalledTimes(1));
    expect(root.querySelectorAll('.insights__waiting li')).toHaveLength(1);
  });

  it('a second press while a mark is being saved is ignored', async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const served = routeFetch({
      'GET /api/insights': () => jsonResponse(200, insights({ waiting: [WAITING, SECOND] })),
      [PATCH_1]: () => jsonResponse(200, { id: WAITING.id, outcome: 'yes', note: null }),
      [`PATCH /api/diary/${SECOND.id}`]: () => jsonResponse(200, { id: SECOND.id, outcome: 'yes', note: null }),
    });
    const slow: typeof served.fetch = async (url, init) => {
      if (init?.method === 'PATCH') await gate;
      return served.fetch(url, init);
    };
    const { root } = await mount(<InsightsView lang="en" api={createInsightsApi(served.fetch)} diary={createAccountApi(slow)} />);
    await waitFor(() => byText(root, 'Waiting for your mark'));
    const buttons = root.querySelectorAll<HTMLElement>('.insights__waiting button');
    await click(buttons[0]);
    await click(buttons[3]); // the second row's first button
    release();
    await waitFor(() => expect(vi.mocked(sendEvent).mock.calls.filter(([e]) => e.name === 'outcome_answered')).toHaveLength(1));
    expect(served.calls.filter((c) => c.method === 'PATCH')).toHaveLength(1);
  });

  it('a late answer to a mark does not put the previous month back (M2)', async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const served = routeFetch({
      'GET /api/insights': () => jsonResponse(200, insights()),
      'GET /api/insights?lang=en&month=2026-10': () => jsonResponse(200, insights({ month: '2026-10', waiting: [] })),
      [PATCH_1]: () => jsonResponse(200, { id: WAITING.id, outcome: 'yes', note: null }),
    });
    const slow: typeof served.fetch = async (url, init) => {
      if (init?.method === 'PATCH') await gate;
      return served.fetch(url, init);
    };
    const { root } = await mount(<InsightsView lang="en" api={createInsightsApi(served.fetch)} diary={createAccountApi(slow)} />);
    await waitFor(() => byText(root, 'Waiting for your mark'));
    await click(root.querySelector<HTMLElement>('.insights__waiting button')!);
    await click(byText(root, 'Previous month', 'button'));
    await waitFor(() => byText(root, 'October 2026'));
    release();
    await waitFor(() => expect(vi.mocked(sendEvent).mock.calls.filter(([e]) => e.name === 'outcome_answered')).toHaveLength(1));
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(queryText(root, 'November 2026')).toBeNull();
    expect(byText(root, 'October 2026')).toBeTruthy();
    expect(served.calls.filter((c) => c.url.startsWith('/api/insights'))).toHaveLength(2); // no reload of November
  });

  it('after a mark the row is gone at once, even when the reload fails, and focus moves to the next row', async () => {
    let marked = false;
    const { api, diary } = setup({
      'GET /api/insights': () => (marked ? jsonResponse(503, { reason: 'db' }) : jsonResponse(200, insights({ waiting: [WAITING, SECOND] }))),
      [PATCH_1]: () => { marked = true; return jsonResponse(200, { id: WAITING.id, outcome: 'yes', note: null }); },
    });
    const { root } = await mount(<InsightsView lang="en" api={api} diary={diary} />);
    await waitFor(() => byText(root, 'Waiting for your mark'));
    await click(root.querySelector<HTMLElement>('.insights__waiting button')!);
    await waitFor(() => root.querySelector('[role="alert"]'));
    const rows = root.querySelectorAll('.insights__waiting li');
    expect(rows).toHaveLength(1);
    expect(rows[0].textContent).toContain('Second?');
    expect(document.activeElement).toBe(rows[0].querySelector('button'));
  });

  it('the last row marked: focus goes to the section heading', async () => {
    let marked = false;
    const { api, diary } = setup({
      'GET /api/insights': () => jsonResponse(200, marked ? insights({ waiting: [] }) : insights()),
      [PATCH_1]: () => { marked = true; return jsonResponse(200, { id: WAITING.id, outcome: 'yes', note: null }); },
    });
    const { root } = await mount(<InsightsView lang="en" api={api} diary={diary} />);
    await waitFor(() => byText(root, 'Waiting for your mark'));
    await click(root.querySelector<HTMLElement>('.insights__waiting button')!);
    await waitFor(() => expect(queryText(root, 'Waiting for your mark')).toBeNull());
    expect(document.activeElement).toBe(root.querySelector('#ins-outcomes'));
  });

  it('after_days does not depend on the real date', async () => {
    vi.setSystemTime(new Date('2026-12-30T12:00:00Z')); // 58 days after the reading
    const { api, diary } = setup({
      'GET /api/insights': () => jsonResponse(200, insights()),
      [PATCH_1]: () => jsonResponse(200, { id: WAITING.id, outcome: 'yes', note: null }),
    });
    const { root } = await mount(<InsightsView lang="en" api={api} diary={diary} />);
    await waitFor(() => byText(root, 'Waiting for your mark'));
    await click(byText(root.querySelector('.insights__waiting')!, 'Partly', 'button'));
    await waitFor(() => expect(vi.mocked(sendEvent)).toHaveBeenCalledWith(expect.objectContaining({
      name: 'outcome_answered', params: { after_days: 30, answer: 'partly' } })));
  });
});
