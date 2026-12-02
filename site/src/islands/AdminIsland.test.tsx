// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { byText, cleanup, click, mount, queryText, submit, typeInto, waitFor } from '../lib/testing/dom';
import { jsonResponse, routeFetch, type Call } from '../lib/testing/fakes';
import { summaryFixture } from '../lib/testing/admin';
import type { Summary } from '../lib/admin';
import AdminIsland, { ADMIN_TITLE } from './AdminIsland';

const NOT_FOUND = { detail: 'Not Found' };
const COSTS = { items: [{ name: 'VPS', usd_month: 30, from: '2026-11-01', to: null }], ai_budget_usd_month: 10 };

function serve(routes: Record<string, (call: Call) => Response>) {
  return routeFetch({
    'GET /api/admin/summary': () => jsonResponse(200, summaryFixture()),
    'GET /api/admin/costs': () => jsonResponse(200, COSTS),
    ...routes,
  });
}

async function open(served: ReturnType<typeof serve>, ready: (root: HTMLElement) => unknown) {
  const mounted = await mount(<AdminIsland fetchFn={served.fetch} />);
  await waitFor(() => ready(mounted.root));
  return mounted;
}

const summaryCalls = (served: ReturnType<typeof serve>) =>
  served.calls.filter((c) => c.url.startsWith('/api/admin/summary')).map((c) => c.url);

afterEach(() => {
  cleanup();
  document.title = '';
});

describe('the admin page (stage 8.4 §2.8)', () => {
  it('shows grey tiles while loading', async () => {
    const served = routeFetch({ 'GET /api/admin/summary': () => new Promise<never>(() => {}) as never,
      'GET /api/admin/costs': () => jsonResponse(200, COSTS) });
    const { root } = await mount(<AdminIsland fetchFn={served.fetch} />);
    expect(root.querySelectorAll('.admin-tile--skeleton')).toHaveLength(6);
    expect(root.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(root.textContent).not.toContain('Админка');
  });

  it('a 404 shows the site\'s ordinary 404 text and never says the page exists', async () => {
    const served = serve({ 'GET /api/admin/summary': () => jsonResponse(404, NOT_FOUND),
      'GET /api/admin/costs': () => jsonResponse(404, NOT_FOUND) });
    const { root } = await open(served, (r) => byText(r, 'This card fell out of the deck'));
    expect(root.textContent).not.toMatch(/Админ|admin/i);
    expect(root.querySelector('[lang="en"]')).not.toBeNull();
    expect(document.title).not.toBe(ADMIN_TITLE);
  });

  it('an error says so and "Повторить" asks again', async () => {
    let fail = true;
    const served = serve({ 'GET /api/admin/summary': () => (fail ? jsonResponse(503, { reason: 'db' }) : jsonResponse(200, summaryFixture())) });
    const { root } = await open(served, (r) => byText(r, 'Не удалось загрузить данные'));
    fail = false;
    await click(byText(root, 'Повторить', 'button'));
    await waitFor(() => byText(root, 'Показано гаданий'));
    expect(queryText(root, 'Не удалось загрузить данные')).toBeNull();
  });

  it('a network failure is an error too', async () => {
    const served = serve({ 'GET /api/admin/costs': () => { throw new TypeError('offline'); } });
    await open(served, (r) => byText(r, 'Не удалось загрузить данные'));
  });

  it('draws the tiles with their change, the Cloudflare link and the title', async () => {
    const served = serve({});
    const { root } = await open(served, (r) => byText(r, 'Показано гаданий'));
    const tile = byText(root, 'Показано гаданий').closest('.admin-tile')!;
    expect(tile.textContent).toContain('120');
    expect(tile.textContent).toContain('+20 % · было 100');
    expect(byText(root, 'Новые аккаунты').closest('.admin-tile')!.textContent).toContain('новое');
    expect(byText(root, 'Новые аккаунты').closest('.admin-tile')!.textContent).toContain('все языки');
    const link = byText<HTMLAnchorElement>(root, 'Посетители — в Cloudflare', 'a');
    expect(link.href).toBe('https://dash.cloudflare.com/abc/web-analytics');
    expect(link.rel).toBe('noopener noreferrer');
    expect(document.title).toBe(ADMIN_TITLE);
    expect(root.querySelectorAll('.admin-bars rect').length).toBe(3); // 30.11: reader + guard, 1.12: reader
    expect(root.textContent).toContain('1 234 567 / 400 000');
    expect(root.querySelectorAll('meter')).toHaveLength(2); // today against the ceiling, the forecast against the budget
    expect(summaryCalls(served)).toEqual(['/api/admin/summary?period=7d&lang=all']);
  });

  it('without a Cloudflare address there is no link; zeros are no error', async () => {
    const empty: Summary = { ...summaryFixture(), cloudflare_url: null };
    empty.tiles.readings_shown = { now: 0, prev: 0 };
    empty.money.forecast.budget_usd = null;
    const { root } = await open(serve({ 'GET /api/admin/summary': () => jsonResponse(200, empty) }),
      (r) => byText(r, 'Показано гаданий'));
    expect(queryText(root, 'Посетители — в Cloudflare')).toBeNull();
    expect(byText(root, 'Показано гаданий').closest('.admin-tile')!.textContent).toContain('—');
    expect(root.querySelectorAll('meter')).toHaveLength(1);
  });

  it('a period or a language asks the summary again; a tool does not', async () => {
    const served = serve({});
    const { root } = await open(served, (r) => byText(r, 'Показано гаданий'));
    await click(byText(root, '30 дней', 'button'));
    await waitFor(() => byText(root, 'Показано гаданий'));
    await click(byText(root, 'ES', 'button'));
    await waitFor(() => byText(root, 'Показано гаданий'));
    expect(summaryCalls(served)).toEqual(['/api/admin/summary?period=7d&lang=all', '/api/admin/summary?period=30d&lang=all',
      '/api/admin/summary?period=30d&lang=es']);
    expect(byText(root, '30 дней', 'button').getAttribute('aria-pressed')).toBe('true');
    expect(served.calls.filter((c) => c.url === '/api/admin/costs')).toHaveLength(1); // the costs are asked once
    expect(byText(root, 'Вошли в аккаунт')).toBeTruthy();
    await click(byText(root, 'Любовь', 'button'));
    expect(summaryCalls(served)).toHaveLength(3);
    expect(queryText(root, 'Вошли в аккаунт')).toBeNull();
    byText(root, 'Вход считается только по всем инструментам.');
    const shown = byText(root, 'Показано гадание').closest('li')!;
    expect(shown.textContent).toContain('8 · 100 % от предыдущего'); // love: 8 shown of 8 revealed
  });

  it('a crisis redirect lights its tile; "ещё рано" for a window not over', async () => {
    const data = summaryFixture();
    data.quality.redirects.crisis = { now: 1, prev: 0 };
    const { root } = await open(serve({ 'GET /api/admin/summary': () => jsonResponse(200, data) }), (r) => byText(r, 'Кризис'));
    expect(byText(root, 'Кризис').closest('.admin-tile')!.classList.contains('admin-tile--alert')).toBe(true);
    expect(byText(root, 'Деньги').closest('.admin-tile')!.classList.contains('admin-tile--alert')).toBe(false);
    expect(byText(root, 'Новички вернулись через 8–30 дней').closest('li')!.textContent).toContain('ещё рано');
    expect(byText(root, 'Новички вернулись через 1–7 дней').closest('li')!.textContent).toContain('40 % (2 из 5)');
  });
});

describe('the costs form on the admin page (stage 8.4 §2.7)', () => {
  it('"Изменить" opens the form; a save stores the list and asks the summary again', async () => {
    let saved: unknown = null;
    const served = serve({ 'PUT /api/admin/costs': (call) => { saved = call.body; return jsonResponse(200, call.body); } });
    const { root } = await open(served, (r) => byText(r, 'Изменить', 'button'));
    await click(byText(root, 'Изменить', 'button'));
    await typeInto(root.querySelector('#cost-0-usd')!, '35');
    await submit(root.querySelector('form')!);
    await waitFor(() => queryText(root, 'Сохранить', 'button') === null);
    expect(saved).toEqual({ items: [{ name: 'VPS', usd_month: 35, from: '2026-11-01', to: null }], ai_budget_usd_month: 10 });
    expect(summaryCalls(served)).toHaveLength(2);
  });

  it('a 404 on saving turns the page into the 404 text', async () => {
    const served = serve({ 'PUT /api/admin/costs': () => jsonResponse(404, NOT_FOUND) });
    const { root } = await open(served, (r) => byText(r, 'Изменить', 'button'));
    await click(byText(root, 'Изменить', 'button'));
    await submit(root.querySelector('form')!);
    await waitFor(() => byText(root, 'This card fell out of the deck'));
  });
});

describe('the admin page: polish after the final review', () => {
  it('the Cloudflare link is a 44 px control', async () => {
    const { root } = await open(serve({}), (r) => byText(r, 'Посетители — в Cloudflare', 'a'));
    expect(byText(root, 'Посетители — в Cloudflare', 'a').classList.contains('admin-link')).toBe(true);
  });

  it('a Cloudflare address that is not https gives no link', async () => {
    const bad: Summary = { ...summaryFixture(), cloudflare_url: 'javascript:alert(1)' };
    const { root } = await open(serve({ 'GET /api/admin/summary': () => jsonResponse(200, bad) }),
      (r) => byText(r, 'Показано гаданий'));
    expect(queryText(root, 'Посетители — в Cloudflare')).toBeNull();
    expect(root.querySelector('a[href^="javascript"]')).toBeNull();
  });

  it('a 404 after the page was shown resets the title', async () => {
    const served = serve({ 'PUT /api/admin/costs': () => jsonResponse(404, NOT_FOUND) });
    const { root } = await open(served, (r) => byText(r, 'Изменить', 'button'));
    expect(document.title).toBe(ADMIN_TITLE);
    await click(byText(root, 'Изменить', 'button'));
    await submit(root.querySelector('form')!);
    await waitFor(() => byText(root, 'This card fell out of the deck'));
    expect(document.title).toBe('Page not found — Arcana Diary');
  });

  it('the period and language choices are disabled while the costs form is open, and the draft stays', async () => {
    const served = serve({});
    const { root } = await open(served, (r) => byText(r, 'Изменить', 'button'));
    await click(byText(root, 'Изменить', 'button'));
    await typeInto(root.querySelector('#cost-0-usd')!, '35');
    const chips = Array.from(root.querySelectorAll<HTMLButtonElement>('.admin__controls .chip'));
    expect(chips.length).toBeGreaterThan(0);
    expect(chips.every((chip) => chip.disabled)).toBe(true);
    await click(byText(root, '30 дней', 'button'));
    expect((root.querySelector('#cost-0-usd') as HTMLInputElement).value).toBe('35');
    expect(summaryCalls(served)).toHaveLength(1);
  });

  it('the loading skeleton is announced as a status', async () => {
    const served = routeFetch({ 'GET /api/admin/summary': () => new Promise<never>(() => {}) as never,
      'GET /api/admin/costs': () => jsonResponse(200, COSTS) });
    const { root } = await mount(<AdminIsland fetchFn={served.fetch} />);
    expect(root.querySelector('[role="status"][aria-busy="true"]')).not.toBeNull();
  });
});
