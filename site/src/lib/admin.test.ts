import { describe, expect, it } from 'vitest';
import { fakeFetch, jsonResponse } from './testing/fakes';
import {
  MAX_ITEMS, change, checkCosts, costsOf, createAdminApi, draftOf, emptyRow, formatCount, formatUsd, share, spanLabel,
  type CostsDraft,
} from './admin';

const ROW = { name: 'VPS', usd: '12,50', from: '2026-11-01', to: '' };
const draft = (...items: CostsDraft['items']): CostsDraft => ({ items, budget: '' });

describe('admin helpers (stage 8.4 §2)', () => {
  it('compares with the previous period in whole percent, "новое" after a zero', () => {
    expect(change({ now: 150, prev: 100 })).toBe('+50 %');
    expect(change({ now: 50, prev: 100 })).toBe('−50 %');
    expect(change({ now: 100, prev: 100 })).toBe('0 %');
    expect(change({ now: 1, prev: 3 })).toBe('−67 %');
    expect(change({ now: 5, prev: 0 })).toBe('новое');
    expect(change({ now: 0, prev: 0 })).toBe('—');
    expect(change({ now: null, prev: 2 })).toBe('—');
  });

  it('writes counts, dollars, shares and spans', () => {
    expect(formatCount(1234567)).toBe('1 234 567');
    expect(formatUsd(12.5)).toBe('$12.50');
    expect(formatUsd(0.0031)).toBe('$0.0031');
    expect(formatUsd(0)).toBe('$0');
    expect(formatUsd(null)).toBe('—');
    expect(share(1, 3)).toBe('33 %');
    expect(share(1, 0)).toBe('—');
    expect(spanLabel({ from: '2026-11-25', to: '2026-12-01', days: 7 })).toBe('25.11–1.12');
    expect(spanLabel({ from: '2026-12-01', to: '2026-12-01', days: 1 })).toBe('1.12');
  });

  it('asks the three admin addresses', async () => {
    const fake = fakeFetch(jsonResponse(200, {}), jsonResponse(200, { items: [], ai_budget_usd_month: null }),
      jsonResponse(200, { items: [], ai_budget_usd_month: 5 }));
    const api = createAdminApi(fake.fetch);
    await api.summary('30d', 'es');
    await api.costs();
    await api.saveCosts({ items: [], ai_budget_usd_month: 5 });
    expect(fake.calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'GET /api/admin/summary?period=30d&lang=es', 'GET /api/admin/costs', 'PUT /api/admin/costs']);
    expect(fake.calls[2].body).toEqual({ items: [], ai_budget_usd_month: 5 });
  });
});

describe('the costs form rules (stage 8.4 §2.7)', () => {
  it('accepts a good form and turns it into the request body', () => {
    const good: CostsDraft = { items: [ROW, { name: ' Domain ', usd: '0', from: '2026-01-01', to: '2026-12-31' }], budget: '30' };
    expect(checkCosts(good)).toEqual({});
    expect(costsOf(good)).toEqual({
      items: [{ name: 'VPS', usd_month: 12.5, from: '2026-11-01', to: null },
        { name: 'Domain', usd_month: 0, from: '2026-01-01', to: '2026-12-31' }],
      ai_budget_usd_month: 30,
    });
    expect(costsOf({ items: [], budget: ' ' }).ai_budget_usd_month).toBeNull();
  });

  it('names every broken field', () => {
    // without a start day the end day is not judged (as the API does)
    expect(Object.keys(checkCosts(draft({ name: '', usd: '1.001', from: '', to: '2026-01-01' })))).toEqual(
      ['items.0.name', 'items.0.usd_month', 'items.0.from']);
    expect(Object.keys(checkCosts(draft({ ...ROW, name: 'x'.repeat(61) })))).toEqual(['items.0.name']);
    expect(Object.keys(checkCosts(draft({ ...ROW, usd: '100000.01' })))).toEqual(['items.0.usd_month']);
    expect(Object.keys(checkCosts(draft({ ...ROW, usd: '-1' })))).toEqual(['items.0.usd_month']);
    expect(Object.keys(checkCosts(draft({ ...ROW, from: '2026-02-30' })))).toEqual(['items.0.from']);
    expect(Object.keys(checkCosts(draft({ ...ROW, to: '2026-10-31' })))).toEqual(['items.0.to']);
    expect(Object.keys(checkCosts({ items: [], budget: 'lots' }))).toEqual(['ai_budget_usd_month']);
    expect(Object.keys(checkCosts({ items: Array(MAX_ITEMS + 1).fill(ROW), budget: '' }))).toEqual(['items']);
    expect(checkCosts(draft({ ...ROW, name: 'x'.repeat(60), usd: '100000', to: '2026-11-01' }))).toEqual({});
  });

  it('starts from what the API has, and a new row starts today', () => {
    expect(draftOf({ items: [{ name: 'VPS', usd_month: 12.5, from: '2026-11-01', to: null }], ai_budget_usd_month: null }))
      .toEqual({ items: [{ name: 'VPS', usd: '12.5', from: '2026-11-01', to: '' }], budget: '' });
    expect(emptyRow('2026-12-01')).toEqual({ name: '', usd: '', from: '2026-12-01', to: '' });
  });
});
