// The admin page's costs form (stage 8.4, spec 2026-12-01 §2.7): the fixed cost items (name, $ a month, from which
// day, to which day) and the monthly AI budget. Broken fields are marked with their line and nothing is sent; "Save"
// replaces the whole list (PUT /api/admin/costs). A refusal of the API (422) marks the fields it names.
import { useState } from 'preact/hooks';
import type { ApiResult } from '../../lib/api';
import {
  MAX_ITEMS, checkCosts, costsOf, draftOf, emptyRow, type CostRowDraft, type Costs, type CostsDraft, type FieldErrors,
} from '../../lib/admin';

interface Props {
  costs: Costs;
  today: string; // a new item starts on this day (YYYY-MM-DD)
  onSave: (costs: Costs) => Promise<ApiResult<Costs>>;
  onCancel: () => void;
}

const SERVER_REFUSED = 'Сервер не принял это поле';

function Field({ id, label, value, error, type = 'text', inputMode, onInput }: {
  id: string; label: string; value: string; error?: string; type?: 'text' | 'date';
  inputMode?: 'decimal'; onInput: (value: string) => void;
}) {
  return (
    <div class="field">
      <label for={id}>{label}</label>
      <input id={id} class="input input--day" type={type} inputMode={inputMode} value={value}
        aria-invalid={error ? 'true' : undefined} aria-describedby={error ? `${id}-error` : undefined}
        onInput={(event) => onInput((event.target as HTMLInputElement).value)} />
      {error ? <p id={`${id}-error`} class="admin-form__error">{error}</p> : null}
    </div>
  );
}

export function AdminCosts({ costs, today, onSave, onCancel }: Props) {
  const [draft, setDraft] = useState<CostsDraft>(() => draftOf(costs));
  const [errors, setErrors] = useState<FieldErrors>({});
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);

  const setRow = (index: number, change: Partial<CostRowDraft>) => setDraft((current) => ({
    ...current, items: current.items.map((row, i) => (i === index ? { ...row, ...change } : row)),
  }));
  const removeRow = (index: number) => {
    setDraft((current) => ({ ...current, items: current.items.filter((_, i) => i !== index) }));
    setErrors({}); // the fields moved: the marks would point at the wrong rows
  };

  const submit = async (event: Event) => {
    event.preventDefault();
    const found = checkCosts(draft);
    setErrors(found);
    setFailed(false);
    if (Object.keys(found).length > 0) return;
    setSaving(true);
    const result = await onSave(costsOf(draft));
    setSaving(false);
    if (result.ok) return;
    const fields = result.status === 422 && Array.isArray(result.body?.fields) ? (result.body.fields as string[]) : [];
    if (fields.length > 0) setErrors(Object.fromEntries(fields.map((field) => [field, SERVER_REFUSED])));
    else setFailed(true);
  };

  return (
    <form class="admin-form" onSubmit={submit} noValidate>
      <h3 class="admin-form__title">Постоянные расходы</h3>
      {errors.items ? <p class="admin-form__error">{errors.items}</p> : null}
      <ol class="admin-form__items">
        {draft.items.map((row, i) => (
          <li key={i} class="admin-form__item">
            <Field id={`cost-${i}-name`} label="Название" value={row.name} error={errors[`items.${i}.name`]}
              onInput={(name) => setRow(i, { name })} />
            <Field id={`cost-${i}-usd`} label="$ в месяц" value={row.usd} inputMode="decimal"
              error={errors[`items.${i}.usd_month`]} onInput={(usd) => setRow(i, { usd })} />
            <Field id={`cost-${i}-from`} label="С какого дня" type="date" value={row.from}
              error={errors[`items.${i}.from`]} onInput={(from) => setRow(i, { from })} />
            <Field id={`cost-${i}-to`} label="По какой день (необязательно)" type="date" value={row.to}
              error={errors[`items.${i}.to`]} onInput={(to) => setRow(i, { to })} />
            <button type="button" class="btn btn--text" aria-label={`Удалить статью ${i + 1}`}
              onClick={() => removeRow(i)}>Удалить</button>
          </li>
        ))}
      </ol>
      <button type="button" class="btn btn--outline" disabled={draft.items.length >= MAX_ITEMS}
        onClick={() => setDraft((current) => ({ ...current, items: [...current.items, emptyRow(today)] }))}>
        Добавить статью
      </button>
      <Field id="cost-budget" label="Бюджет на ИИ в месяц, $ (необязательно)" value={draft.budget} inputMode="decimal"
        error={errors.ai_budget_usd_month} onInput={(budget) => setDraft((current) => ({ ...current, budget }))} />
      {failed ? <p class="admin-form__error" role="alert">Не удалось сохранить. Попробуйте ещё раз.</p> : null}
      <div class="admin-form__actions">
        <button type="submit" class="btn btn--ink" disabled={saving}>Сохранить</button>
        <button type="button" class="btn btn--outline" onClick={onCancel}>Отмена</button>
      </div>
    </form>
  );
}
