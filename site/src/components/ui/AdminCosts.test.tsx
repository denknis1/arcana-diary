// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { ApiResult } from '../../lib/api';
import type { Costs } from '../../lib/admin';
import { byText, cleanup, click, mount, submit, typeInto } from '../../lib/testing/dom';
import { AdminCosts } from './AdminCosts';

const COSTS: Costs = { items: [{ name: 'VPS', usd_month: 30, from: '2026-11-01', to: null }], ai_budget_usd_month: 10 };
const ok = (costs: Costs): ApiResult<Costs> => ({ ok: true, status: 200, data: costs });

async function form(onSave = vi.fn(async (c: Costs) => ok(c)), costs = COSTS) {
  const onCancel = vi.fn();
  const { root } = await mount(<AdminCosts costs={costs} today="2026-12-01" onSave={onSave} onCancel={onCancel} />);
  return { root, onSave, onCancel };
}

afterEach(cleanup);

describe('the costs form (stage 8.4 §2.7)', () => {
  it('starts from the stored list and the budget', async () => {
    const { root } = await form();
    expect((root.querySelector('#cost-0-name') as HTMLInputElement).value).toBe('VPS');
    expect((root.querySelector('#cost-0-usd') as HTMLInputElement).value).toBe('30');
    expect((root.querySelector('#cost-0-from') as HTMLInputElement).type).toBe('date');
    expect((root.querySelector('#cost-budget') as HTMLInputElement).value).toBe('10');
  });

  it('marks broken fields with their line and sends nothing', async () => {
    const { root, onSave } = await form();
    await typeInto(root.querySelector('#cost-0-name')!, '');
    await typeInto(root.querySelector('#cost-0-usd')!, '12.345');
    await typeInto(root.querySelector('#cost-0-to')!, '2026-10-01');
    await typeInto(root.querySelector('#cost-budget')!, 'lots');
    await submit(root.querySelector('form')!);
    expect(root.querySelector('#cost-0-name')!.getAttribute('aria-invalid')).toBe('true');
    expect(root.querySelector('#cost-0-name')!.getAttribute('aria-describedby')).toBe('cost-0-name-error');
    byText(root, 'Название — от 1 до 60 знаков');
    byText(root, 'Сумма — от 0 до 100 000, два знака после запятой');
    byText(root, 'День окончания — не раньше начала');
    byText(root, 'Бюджет — пусто или от 0 до 100 000');
    expect(onSave).not.toHaveBeenCalled();
  });

  it('adds and removes items and saves the whole list', async () => {
    const { root, onSave } = await form();
    await click(byText(root, 'Добавить статью', 'button'));
    expect((root.querySelector('#cost-1-from') as HTMLInputElement).value).toBe('2026-12-01');
    await typeInto(root.querySelector('#cost-1-name')!, 'Domain');
    await typeInto(root.querySelector('#cost-1-usd')!, '1,25');
    await click(root.querySelector('button[aria-label="Удалить статью 1"]')!);
    await typeInto(root.querySelector('#cost-budget')!, '');
    await submit(root.querySelector('form')!);
    expect(onSave).toHaveBeenCalledWith({ items: [{ name: 'Domain', usd_month: 1.25, from: '2026-12-01', to: null }],
      ai_budget_usd_month: null });
  });

  it('a refusal of the API marks the fields it names; another failure says so', async () => {
    let answer: ApiResult<Costs> = { ok: false, status: 422, error: 'other', body: { reason: 'invalid', fields: ['items.0.name'] } };
    const { root } = await form(vi.fn(async () => answer));
    await submit(root.querySelector('form')!);
    byText(root, 'Сервер не принял это поле');
    answer = { ok: false, status: 503, error: 'unavailable', body: { reason: 'db' } };
    await submit(root.querySelector('form')!);
    byText(root, 'Не удалось сохранить. Попробуйте ещё раз.');
  });

  it('cannot add a 31st item; "Отмена" closes it', async () => {
    const many: Costs = { items: Array.from({ length: 30 }, (_, i) => ({ name: `C${i}`, usd_month: 1, from: '2026-11-01', to: null })),
      ai_budget_usd_month: null };
    const { root, onCancel } = await form(undefined, many);
    expect(byText<HTMLButtonElement>(root, 'Добавить статью', 'button').disabled).toBe(true);
    await click(byText(root, 'Отмена', 'button'));
    expect(onCancel).toHaveBeenCalledOnce();
  });
});
