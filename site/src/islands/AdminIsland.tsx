// The owner's admin page on /admin (stage 8.4, spec 2026-12-01 §2, §6): the site's own numbers in Russian. It asks
// GET /api/admin/summary and /api/admin/costs with the sign-in token, as the diary does (siteFetch); the API answers
// 404 to anyone but the accounts of ADMIN_USER_IDS, and then this page shows the site's ordinary 404 text (EN — there
// is no Russian one) and never says that an admin page exists. A new period or language asks the summary again; the
// funnel's tool is chosen on the page, without a request. Bars are drawn with SVG, colours only from the tokens.
import type { ComponentChildren } from 'preact';
import { useEffect, useMemo, useRef, useState } from 'preact/hooks';
import { t } from '../i18n';
import type { FetchFn } from '../lib/api';
import {
  ALL_LANGS, LANGS, NOT_LOADED, PERIODS, PURPOSES, REDIRECTS, STEPS, TOOLS, change, createAdminApi, formatCount,
  formatUsd, share, spanLabel, type Costs, type DayBar, type LangKey, type Pair, type PeriodKey, type ReturnWindow,
  type Summary, type ToolKey,
} from '../lib/admin';
import { pagePath } from '../lib/routes';
import { siteFetch } from '../lib/siteApi';
import { AdminCosts } from '../components/ui/AdminCosts';

type Status = 'loading' | 'ready' | 'failed' | 'hidden';

export const ADMIN_TITLE = 'Админка — Arcana Diary';

function NotFound() {
  const d = t('en');
  const links = [
    { href: pagePath('home', 'en'), label: d.notFoundReading },
    { href: pagePath('yes_no', 'en'), label: d.navYesNo },
    { href: pagePath('daily', 'en'), label: d.navDaily },
  ];
  return (
    <div lang="en">
      <section class="page-hero">
        <p class="eyebrow">{d.notFoundEyebrow}</p>
        <h1 class="display">{d.notFoundH1}</h1>
        <p class="lead">{d.notFoundLead}</p>
      </section>
      <nav class="page-section" aria-label={d.notFoundNav}>
        <ul class="link-list">
          {links.map((link) => <li key={link.href}><a href={link.href}><span class="link-list__name">{link.label}</span></a></li>)}
        </ul>
      </nav>
    </div>
  );
}

function Choice<K extends string>({ label, options, value, onChoose, disabled }: {
  label: string; options: ReadonlyArray<readonly [K, string]>; value: K; onChoose: (key: K) => void; disabled?: boolean;
}) {
  return (
    <div class="chips" role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <button key={key} type="button" class="chip chip--day" aria-pressed={key === value ? 'true' : 'false'}
          disabled={disabled} onClick={() => onChoose(key)}>{text}</button>
      ))}
    </div>
  );
}

/** "+50 % · было 10": the change against the previous period, with its value. */
function versus(pair: Pair<number | null>, write: (value: number | null) => string): string {
  return `${change(pair)} · было ${write(pair.prev)}`;
}

const count = (value: number | null) => (value === null ? '—' : formatCount(value));

function Tile({ label, pair, write = count, alert = false, note }: {
  label: string; pair: Pair<number | null>; write?: (value: number | null) => string; alert?: boolean; note?: string;
}) {
  return (
    <div class={alert ? 'admin-tile admin-tile--alert' : 'admin-tile'}>
      <p class="admin-tile__label">{label}</p>
      <p class="admin-tile__value">{write(pair.now)}</p>
      <p class="admin-tile__change">{versus(pair, write)}</p>
      {note ? <p class="admin-tile__note">{note}</p> : null}
    </div>
  );
}

function Line({ label, pair, write = count, note }: {
  label: string; pair: Pair<number | null>; write?: (value: number | null) => string; note?: string;
}) {
  return (
    <li class="admin-line">
      <span>{label}</span> <strong>{write(pair.now)}</strong> <span class="muted">({versus(pair, write)})</span>
      {note ? <span class="admin-line__note"> {note}</span> : null}
    </li>
  );
}

function Section({ title, note, children }: { title: string; note?: string; children: ComponentChildren }) {
  return (
    <section class="admin-section">
      <h2 class="admin-section__title">{title}{note ? <span class="admin-section__note"> · {note}</span> : null}</h2>
      {children}
    </section>
  );
}

const BAR_W = 12;
const BAR_GAP = 4;
const BARS_H = 120;

function DayBars({ days }: { days: DayBar[] }) {
  const top = Math.max(...days.map((d) => d.total), 0);
  const width = days.length * (BAR_W + BAR_GAP);
  const label = `Расход на ИИ по дням: ${days.map((d) => `${spanLabel({ from: d.day, to: d.day, days: 1 })} ${formatUsd(d.total)}`).join(', ')}`;
  return (
    <figure class="admin-bars">
      <svg viewBox={`0 0 ${width} ${BARS_H}`} role="img" aria-label={label} preserveAspectRatio="none">
        {days.map((d, i) => {
          let y = BARS_H;
          return PURPOSES.map(([key]) => {
            const h = top > 0 ? (d[key] / top) * BARS_H : 0;
            y -= h;
            return h > 0 ? <rect key={`${d.day}-${key}`} class={`admin-bars__part admin-bars__part--${key}`}
              x={i * (BAR_W + BAR_GAP)} y={y} width={BAR_W} height={h} /> : null;
          });
        })}
      </svg>
      <figcaption>
        <ul class="admin-legend">
          {PURPOSES.map(([key, text]) => <li key={key}><span class={`admin-legend__swatch admin-bars__part--${key}`} />{text}</li>)}
        </ul>
      </figcaption>
    </figure>
  );
}

function Money({ data, costs, onEdit }: { data: Summary; costs: Costs | null; onEdit: () => void }) {
  const { money } = data;
  const { forecast } = money;
  return (
    <Section title="Деньги" note={ALL_LANGS}>
      <h3 class="admin-sub">Расход на ИИ по дням</h3>
      <DayBars days={money.by_day} />
      <h3 class="admin-sub">По моделям</h3>
      <div class="admin-table">
        <table>
          <thead><tr><th scope="col">Модель</th><th scope="col">Вызовы</th><th scope="col">Токены вход / выход</th><th scope="col">$</th><th scope="col">Средний вызов</th></tr></thead>
          <tbody>
            {money.by_model.length === 0 ? <tr><td colSpan={5}>Вызовов нет</td></tr> : money.by_model.map((m) => (
              <tr key={m.model}><td>{m.model}</td><td>{formatCount(m.calls)}</td>
                <td>{formatCount(m.tokens_in)} / {formatCount(m.tokens_out)}</td><td>{formatUsd(m.usd)}</td>
                <td>{formatUsd(m.usd_per_call)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3 class="admin-sub">Сегодня против суточного предела</h3>
      <p>{formatUsd(money.today.spent_usd)} из {formatUsd(money.today.limit_usd)}</p>
      <meter class="admin-meter" min={0} max={money.today.limit_usd} value={money.today.spent_usd}
        aria-label="Расход сегодня от суточного предела" />
      <h3 class="admin-sub">Прогноз на месяц</h3>
      <p>
        {formatUsd(forecast.forecast_usd)}: потрачено {formatUsd(forecast.month_spent_usd)} + {formatUsd(forecast.avg_day_usd)} в
        день × {forecast.days_left}
      </p>
      {forecast.budget_usd !== null ? (
        <>
          <p>Бюджет на ИИ в месяц: {formatUsd(forecast.budget_usd)}</p>
          <meter class="admin-meter" min={0} max={forecast.budget_usd} value={forecast.forecast_usd}
            aria-label="Прогноз от бюджета на ИИ" />
        </>
      ) : null}
      <h3 class="admin-sub">Постоянные расходы</h3>
      {money.fixed.items.length === 0 ? <p>Статей нет</p> : (
        <ul class="admin-list">
          {money.fixed.items.map((item, i) => (
            <li key={i}>{item.name}: {formatUsd(item.usd_month)} в месяц, с {item.from}{item.to ? ` по ${item.to}` : ''} —
              за период {formatUsd(item.usd_period.now)}</li>
          ))}
        </ul>
      )}
      <ul class="admin-list"><Line label="Итого за период" pair={money.fixed.total_usd} write={formatUsd} /></ul>
      {costs !== null ? <button type="button" class="btn btn--outline" onClick={onEdit}>Изменить</button> : null}
    </Section>
  );
}

function Funnel({ data, tool, onTool }: { data: Summary; tool: ToolKey; onTool: (tool: ToolKey) => void }) {
  const steps = data.funnel.tools[tool];
  const shown = data.funnel.steps.filter((step) => steps[step] !== undefined);
  return (
    <Section title="Воронка">
      <Choice label="Инструмент" options={TOOLS} value={tool} onChoose={onTool} />
      <ol class="admin-funnel">
        {shown.map((step, i) => {
          const pair = steps[step]!;
          const before = i > 0 ? steps[shown[i - 1]]!.now : null;
          return (
            <li key={step} class="admin-line">
              <span>{STEPS[step]}</span> <strong>{formatCount(pair.now)}</strong>
              {before !== null ? <span> · {share(pair.now, before)} от предыдущего</span> : null}
              <span class="muted"> ({versus(pair, count)})</span>
            </li>
          );
        })}
      </ol>
      {tool !== 'all' ? <p class="muted">Вход считается только по всем инструментам.</p> : null}
    </Section>
  );
}

function windowLine(label: string, w: ReturnWindow) {
  const text = w.eligible.now === 0 ? 'ещё рано' : `${share(w.returned.now, w.eligible.now)} (${formatCount(w.returned.now)} из ${formatCount(w.eligible.now)})`;
  return <li class="admin-line"><span>{label}</span> <strong>{text}</strong></li>;
}

function Retention({ data }: { data: Summary }) {
  const r = data.retention;
  return (
    <Section title="Удержание" note={ALL_LANGS}>
      <ul class="admin-list">
        <Line label="Вернувшиеся (активны 2 дня и больше)" pair={r.returning}
          note={`из ${formatCount(data.tiles.active_accounts.now)} активных`} />
        {windowLine('Новички вернулись через 1–7 дней', r.newcomers.d1_7)}
        {windowLine('Новички вернулись через 8–30 дней', r.newcomers.d8_30)}
      </ul>
      <h3 class="admin-sub">Карта дня</h3>
      <ul class="admin-list">
        <Line label="Аккаунтами" pair={r.daily.accounts} />
        <Line label="Гостями" pair={r.daily.guests} note={r.daily.guests_partial ? 'неполные данные' : undefined} />
        <Line label="Вечерних отметок" pair={r.daily.felt} />
      </ul>
      <h3 class="admin-sub">Напоминания</h3>
      <ul class="admin-list">
        <li class="admin-line">Подписок сейчас: <strong>{formatCount(r.push.subscribed_accounts)}</strong> аккаунтов,{' '}
          <strong>{formatCount(r.push.subscribed_guests)}</strong> гостей</li>
        <Line label="Включений" pair={r.push.enabled} />
        <Line label="Нажатий" pair={r.push.clicks} />
      </ul>
      <h3 class="admin-sub">С фильтром языка</h3>
      <ul class="admin-list">
        <Line label="Итогов месяца" pair={r.summaries} />
        <Line label="«Сбылось?» — да" pair={r.outcomes.yes} />
        <Line label="«Сбылось?» — частично" pair={r.outcomes.partly} />
        <Line label="«Сбылось?» — нет" pair={r.outcomes.no} />
      </ul>
    </Section>
  );
}

function Plus({ data }: { data: Summary }) {
  return (
    <Section title="Спрос на Plus">
      <ul class="admin-list">
        <Line label="Карточка Plus у лимита" pair={data.plus.views.limit} />
        <Line label="Карточка Plus в дневнике" pair={data.plus.views.diary} />
        <Line label="Новых в листе ожидания" pair={data.plus.waitlist} />
      </ul>
    </Section>
  );
}

const ms = (value: number | null) => (value === null ? '—' : `${formatCount(value)} мс`);

function Quality({ data }: { data: Summary }) {
  const q = data.quality;
  return (
    <Section title="Качество и безопасность">
      <h3 class="admin-sub">Время ответа модели (гадание, все языки)</h3>
      <ul class="admin-list">
        <Line label="Первое слово, медиана" pair={q.latency_ms.first_token.p50} write={ms} />
        <Line label="Первое слово, 90-й процентиль" pair={q.latency_ms.first_token.p90} write={ms} />
        <Line label="Весь ответ, медиана" pair={q.latency_ms.total.p50} write={ms} />
        <Line label="Весь ответ, 90-й процентиль" pair={q.latency_ms.total.p90} write={ms} />
      </ul>
      <h3 class="admin-sub">Отказы модели (все языки)</h3>
      {q.refusals.length === 0 ? <p>Отказов нет</p> : (
        <ul class="admin-list">
          {q.refusals.map((r) => <Line key={r.category} label={r.category} pair={{ now: r.now, prev: r.prev }} />)}
        </ul>
      )}
      <h3 class="admin-sub">Запасные ответы</h3>
      <p>{share(q.fallback.fallback.now, q.fallback.answered.now)} гаданий ({formatCount(q.fallback.fallback.now)} из{' '}
        {formatCount(q.fallback.answered.now)}); было {share(q.fallback.fallback.prev, q.fallback.answered.prev)}</p>
      <h3 class="admin-sub">Перенаправления</h3>
      <div class="admin-tiles">
        {REDIRECTS.map(([key, label]) => (
          <Tile key={key} label={label} pair={q.redirects[key]} alert={key === 'crisis' && q.redirects.crisis.now > 0} />
        ))}
      </div>
    </Section>
  );
}

function Skeleton() {
  return (
    <div class="admin-tiles" role="status" aria-busy="true" aria-label="Загрузка">
      {[0, 1, 2, 3, 4, 5].map((i) => <div key={i} class="admin-tile admin-tile--skeleton" />)}
    </div>
  );
}

export default function AdminIsland({ fetchFn }: { fetchFn?: FetchFn }) {
  const api = useMemo(() => createAdminApi(fetchFn ?? siteFetch()), []);
  const [status, setStatus] = useState<Status>('loading');
  const [period, setPeriod] = useState<PeriodKey>('7d');
  const [lang, setLang] = useState<LangKey>('all');
  const [tool, setTool] = useState<ToolKey>('all');
  const [data, setData] = useState<Summary | null>(null);
  const [costs, setCosts] = useState<Costs | null>(null);
  const [editing, setEditing] = useState(false);
  const round = useRef(0);

  const load = async (p: PeriodKey, l: LangKey, withCosts: boolean) => {
    const mine = ++round.current;
    setStatus('loading');
    const [summary, stored] = await Promise.all([api.summary(p, l), withCosts ? api.costs() : Promise.resolve(null)]);
    if (mine !== round.current) return; // a newer choice is on its way
    if ((!summary.ok && summary.status === 404) || (stored && !stored.ok && stored.status === 404)) {
      setStatus('hidden');
      return;
    }
    if (!summary.ok || (stored && !stored.ok)) {
      setStatus('failed');
      return;
    }
    setData(summary.data);
    if (stored && stored.ok) setCosts(stored.data);
    setStatus('ready');
  };

  useEffect(() => { void load(period, lang, true); }, []);
  useEffect(() => {
    if (status === 'ready') document.title = ADMIN_TITLE;
    if (status === 'hidden') document.title = t('en').notFoundTitle; // the 404 text carries the 404 title too
  }, [status]);

  if (status === 'hidden') return <NotFound />;
  if (status === 'loading' && data === null) return <Skeleton />; // the first load: nothing about the page yet

  const choosePeriod = (key: PeriodKey) => { setPeriod(key); void load(key, lang, false); };
  const chooseLang = (key: LangKey) => { setLang(key); void load(period, key, false); };
  const save = async (next: Costs) => {
    const result = await api.saveCosts(next);
    if (result.ok) {
      setCosts(result.data);
      setEditing(false);
      void load(period, lang, false); // the fixed costs of the period changed
    } else if (result.status === 404) setStatus('hidden');
    return result;
  };

  return (
    <div class="admin" lang="ru">
      <h1 class="admin__title">Админка</h1>
      <div class="admin__controls">
        <Choice label="Период" options={PERIODS} value={period} onChoose={choosePeriod} disabled={editing} />
        <Choice label="Язык сайта" options={LANGS} value={lang} onChoose={chooseLang} disabled={editing} />
        {data ? <p class="muted">{spanLabel(data.period.now)} против {spanLabel(data.period.prev)} · дни по UTC</p> : null}
      </div>
      {status === 'failed' ? (
        <div class="admin__error">
          <p role="alert">{NOT_LOADED}</p>
          <button type="button" class="btn btn--outline" onClick={() => void load(period, lang, costs === null)}>Повторить</button>
        </div>
      ) : null}
      {status === 'loading' ? <Skeleton /> : null}
      {status === 'ready' && data ? (
        <div class="admin__grid">
          <Section title="Сводка">
            <div class="admin-tiles">
              <Tile label="Показано гаданий" pair={data.tiles.readings_shown} />
              <Tile label="Новые аккаунты" pair={data.tiles.new_accounts} note={ALL_LANGS} />
              <Tile label="Активные аккаунты" pair={data.tiles.active_accounts} note={ALL_LANGS} />
              <Tile label="Расход на ИИ, $" pair={data.tiles.ai_usd} write={formatUsd} note={ALL_LANGS} />
              <Tile label="Цена одного гадания, $" pair={data.tiles.cost_per_reading_usd} write={formatUsd} note={ALL_LANGS} />
              <Tile label="Полная стоимость, $" pair={data.tiles.total_usd} write={formatUsd} note={ALL_LANGS} />
            </div>
            {data.cloudflare_url && /^https:\/\//.test(data.cloudflare_url) ? (
              <p><a class="admin-link" href={data.cloudflare_url} target="_blank" rel="noopener noreferrer">Посетители — в Cloudflare</a></p>
            ) : null}
          </Section>
          <Money data={data} costs={costs} onEdit={() => setEditing(true)} />
          {editing && costs ? (
            <AdminCosts costs={costs} today={data.period.today} onSave={save} onCancel={() => setEditing(false)} />
          ) : null}
          <Funnel data={data} tool={tool} onTool={setTool} />
          <Retention data={data} />
          <Plus data={data} />
          <Quality data={data} />
        </div>
      ) : null}
    </div>
  );
}
