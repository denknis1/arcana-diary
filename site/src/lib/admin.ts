// The owner's admin page (stage 8.4, spec 2026-12-01 §2, §4): the shape of GET /api/admin/summary and of
// /api/admin/costs, their requests, and the pure helpers the page draws from. The page is in Russian and only the
// owner reads it, so its words live here, not in src/i18n (which holds the visitors' EN and ES). Nothing here is
// sent to an event.
import { callJson, withQuery, type ApiResult, type FetchFn } from './api';

export type PeriodKey = 'today' | '7d' | '30d' | 'month' | 'prev_month';
export type LangKey = 'all' | 'en' | 'es';
export type ToolKey = 'all' | 'home' | 'one_card' | 'yes_no' | 'love' | 'daily' | 'three_cards' | 'celtic_cross';
export type StepKey = 'tool_view' | 'draw_click' | 'cards_revealed' | 'reading_shown' | 'save_click' | 'signup_done';
export type PurposeKey = 'reader' | 'followup' | 'daily' | 'guard' | 'rewrite' | 'summary';

export interface Pair<T = number> {
  now: T;
  prev: T;
}

export interface SpanJson {
  from: string;
  to: string;
  days: number;
}

export type DayBar = { day: string; total: number } & Record<PurposeKey, number>;

export interface ModelRow {
  model: string;
  calls: number;
  tokens_in: number;
  tokens_out: number;
  usd: number;
  usd_per_call: number | null;
}

export interface FixedRow {
  name: string;
  usd_month: number;
  from: string;
  to: string | null;
  usd_period: Pair;
}

export interface ReturnWindow {
  eligible: Pair;
  returned: Pair;
}

/** GET /api/admin/summary (api/app/routes/admin.py): every count is a pair, the period and the one before it. */
export interface Summary {
  period: { key: PeriodKey; lang: LangKey; today: string; now: SpanJson; prev: SpanJson };
  cloudflare_url: string | null;
  tiles: {
    readings_shown: Pair;
    new_accounts: Pair;
    active_accounts: Pair;
    ai_usd: Pair;
    cost_per_reading_usd: Pair<number | null>;
    total_usd: Pair;
  };
  money: {
    ai_usd: Pair;
    by_day: DayBar[];
    by_model: ModelRow[];
    today: { spent_usd: number; limit_usd: number };
    forecast: { month_spent_usd: number; avg_day_usd: number; days_left: number; forecast_usd: number; budget_usd: number | null };
    fixed: { items: FixedRow[]; total_usd: Pair };
  };
  funnel: { steps: StepKey[]; tools: Record<ToolKey, Partial<Record<StepKey, Pair>>> };
  retention: {
    returning: Pair;
    newcomers: { d1_7: ReturnWindow; d8_30: ReturnWindow };
    daily: { accounts: Pair; guests: Pair; felt: Pair; guests_partial: boolean };
    push: { subscribed_accounts: number; subscribed_guests: number; enabled: Pair; clicks: Pair };
    summaries: Pair;
    outcomes: Record<'yes' | 'partly' | 'no', Pair>;
  };
  plus: { views: Record<'limit' | 'diary', Pair>; waitlist: Pair };
  quality: {
    latency_ms: Record<'first_token' | 'total', Record<'p50' | 'p90', Pair<number | null>>>;
    refusals: Array<{ category: string; now: number; prev: number }>;
    fallback: { fallback: Pair; answered: Pair };
    redirects: Record<'money' | 'topic' | 'person' | 'crisis', Pair>;
  };
}

export interface CostItem {
  name: string;
  usd_month: number;
  from: string;
  to: string | null;
}

/** GET and PUT /api/admin/costs: PUT with the same body replaces everything. */
export interface Costs {
  items: CostItem[];
  ai_budget_usd_month: number | null;
}

export interface AdminApi {
  summary(period: PeriodKey, lang: LangKey): Promise<ApiResult<Summary>>;
  costs(): Promise<ApiResult<Costs>>;
  saveCosts(costs: Costs): Promise<ApiResult<Costs>>;
}

export function createAdminApi(fetchFn: FetchFn): AdminApi {
  return {
    summary: (period, lang) => callJson(fetchFn, withQuery('/api/admin/summary', { period, lang })),
    costs: () => callJson(fetchFn, '/api/admin/costs'),
    saveCosts: (costs) => callJson(fetchFn, '/api/admin/costs', {
      method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify(costs),
    }),
  };
}

export const PERIODS: ReadonlyArray<readonly [PeriodKey, string]> = [
  ['today', 'Сегодня'], ['7d', '7 дней'], ['30d', '30 дней'], ['month', 'Этот месяц'], ['prev_month', 'Прошлый месяц'],
];
export const LANGS: ReadonlyArray<readonly [LangKey, string]> = [['all', 'Все'], ['en', 'EN'], ['es', 'ES']];
export const TOOLS: ReadonlyArray<readonly [ToolKey, string]> = [
  ['all', 'Все'], ['home', 'Главная'], ['one_card', 'Одна карта'], ['yes_no', 'Да или нет'], ['love', 'Любовь'],
  ['daily', 'Карта дня'], ['three_cards', 'Три карты'], ['celtic_cross', 'Кельтский крест'],
];
export const STEPS: Readonly<Record<StepKey, string>> = {
  tool_view: 'Открыли инструмент', draw_click: 'Нажали «Вытянуть»', cards_revealed: 'Карты открылись',
  reading_shown: 'Показано гадание', save_click: 'Нажали «Сохранить»', signup_done: 'Вошли в аккаунт',
};
export const PURPOSES: ReadonlyArray<readonly [PurposeKey, string]> = [
  ['reader', 'Гадание'], ['followup', 'Уточнение'], ['daily', 'Карта дня'], ['guard', 'Проверка вопроса'],
  ['rewrite', 'Переписывание'], ['summary', 'Итог месяца'],
];
export const REDIRECTS: ReadonlyArray<readonly ['money' | 'topic' | 'person' | 'crisis', string]> = [
  ['money', 'Деньги'], ['topic', 'Тема'], ['person', 'Другой человек'], ['crisis', 'Кризис'],
];
export const ALL_LANGS = 'все языки';
export const NOT_LOADED = 'Не удалось загрузить данные';

const NBSP = ' ';
const MINUS = '−';

/** Spec §2: the difference with the previous period in whole percent; "новое" when the previous one was 0 and this
 * one is not; "—" when there is nothing to compare (both 0, or a value is missing). */
export function change(pair: Pair<number | null>): string {
  const { now, prev } = pair;
  if (now === null || prev === null || (now === 0 && prev === 0)) return '—';
  if (prev === 0) return 'новое';
  const percent = Math.round(((now - prev) / prev) * 100);
  if (percent === 0) return `0${NBSP}%`;
  return `${percent > 0 ? '+' : MINUS}${Math.abs(percent)}${NBSP}%`;
}

/** A whole number with thin groups: 12 345. */
export function formatCount(value: number): string {
  return String(Math.round(value)).replace(/\B(?=(\d{3})+(?!\d))/g, NBSP);
}

/** Dollars: two decimals from a cent up, four below it (a cheap call), "—" for none. */
export function formatUsd(value: number | null): string {
  if (value === null) return '—';
  if (value === 0) return '$0';
  return `$${Math.abs(value) < 0.01 ? value.toFixed(4) : value.toFixed(2)}`;
}

/** part of whole in whole percent, "—" when whole is 0. */
export function share(part: number, whole: number): string {
  return whole > 0 ? `${Math.round((part / whole) * 100)}${NBSP}%` : '—';
}

/** "1.12–7.12" from two ISO days. */
export function spanLabel(span: SpanJson): string {
  const short = (iso: string) => `${Number(iso.slice(8, 10))}.${iso.slice(5, 7)}`;
  return span.from === span.to ? short(span.from) : `${short(span.from)}–${short(span.to)}`;
}

// --- the costs form (spec §2.7); the API checks the same rules (api/app/admin/costs.py) ---

export const MAX_ITEMS = 30;
export const NAME_MAX = 60;
export const USD_MAX = 100_000;

/** What the form holds: the fields as typed. */
export interface CostRowDraft {
  name: string;
  usd: string;
  from: string;
  to: string;
}

export interface CostsDraft {
  items: CostRowDraft[];
  budget: string;
}

export type FieldErrors = Record<string, string>;

const USD = /^\d{1,6}(?:[.,]\d{1,2})?$/;
const DAY = /^\d{4}-\d{2}-\d{2}$/;

function parseUsd(text: string): number | null {
  const trimmed = text.trim();
  if (!USD.test(trimmed)) return null;
  const value = Number(trimmed.replace(',', '.'));
  return value <= USD_MAX ? value : null;
}

function validDay(text: string): boolean {
  if (!DAY.test(text)) return false;
  const date = new Date(`${text}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === text;
}

export function draftOf(costs: Costs): CostsDraft {
  return {
    items: costs.items.map((i) => ({ name: i.name, usd: String(i.usd_month), from: i.from, to: i.to ?? '' })),
    budget: costs.ai_budget_usd_month === null ? '' : String(costs.ai_budget_usd_month),
  };
}

export function emptyRow(today: string): CostRowDraft {
  return { name: '', usd: '', from: today, to: '' };
}

/** The form's errors by field ("items.0.name", "ai_budget_usd_month"); empty when the form can be sent. */
export function checkCosts(draft: CostsDraft): FieldErrors {
  const errors: FieldErrors = {};
  if (draft.items.length > MAX_ITEMS) errors.items = `Не больше ${MAX_ITEMS} статей`;
  draft.items.forEach((row, i) => {
    const name = row.name.trim();
    if (name.length < 1 || name.length > NAME_MAX) errors[`items.${i}.name`] = `Название — от 1 до ${NAME_MAX} знаков`;
    if (parseUsd(row.usd) === null) errors[`items.${i}.usd_month`] = 'Сумма — от 0 до 100 000, два знака после запятой';
    if (!validDay(row.from)) errors[`items.${i}.from`] = 'Укажите день начала';
    if (row.to !== '' && (!validDay(row.to) || (validDay(row.from) && row.to < row.from))) {
      errors[`items.${i}.to`] = 'День окончания — не раньше начала';
    }
  });
  if (draft.budget.trim() !== '' && parseUsd(draft.budget) === null) {
    errors.ai_budget_usd_month = 'Бюджет — пусто или от 0 до 100 000';
  }
  return errors;
}

/** The body of PUT /api/admin/costs from a form without errors. */
export function costsOf(draft: CostsDraft): Costs {
  return {
    items: draft.items.map((row) => ({ name: row.name.trim(), usd_month: parseUsd(row.usd) ?? 0, from: row.from,
      to: row.to === '' ? null : row.to })),
    ai_budget_usd_month: draft.budget.trim() === '' ? null : parseUsd(draft.budget),
  };
}
