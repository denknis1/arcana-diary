// Stage 8.4: an answer of GET /api/admin/summary for the admin page's tests, with every block filled.
import type { Pair, Summary } from '../admin';

const p = (now: number, prev: number): Pair => ({ now, prev });
const zero = { reader: 0, followup: 0, daily: 0, guard: 0, rewrite: 0, summary: 0 };
const steps = (n: number) => ({ tool_view: p(n * 10, n * 8), draw_click: p(n * 5, n * 4), cards_revealed: p(n * 4, n * 4),
  reading_shown: p(n * 4, n * 3), save_click: p(n, n) });

export function summaryFixture(): Summary {
  return {
    period: { key: '7d', lang: 'all', today: '2026-12-01', now: { from: '2026-11-25', to: '2026-12-01', days: 7 },
      prev: { from: '2026-11-18', to: '2026-11-24', days: 7 } },
    cloudflare_url: 'https://dash.cloudflare.com/abc/web-analytics',
    tiles: { readings_shown: p(120, 100), new_accounts: p(6, 0), active_accounts: p(14, 10), ai_usd: p(1.2, 1),
      cost_per_reading_usd: p(0.01, 0.01), total_usd: p(8.2, 8) },
    money: {
      ai_usd: p(1.2, 1),
      by_day: [{ day: '2026-11-30', ...zero, reader: 0.5, guard: 0.1, total: 0.6 },
        { day: '2026-12-01', ...zero, reader: 0.6, total: 0.6 }],
      by_model: [{ model: 'claude-haiku-5-5', calls: 1200, tokens_in: 1234567, tokens_out: 400000, usd: 1.2, usd_per_call: 0.001 }],
      today: { spent_usd: 0.6, limit_usd: 5 },
      forecast: { month_spent_usd: 0.6, avg_day_usd: 0.2, days_left: 30, forecast_usd: 6.6, budget_usd: 10 },
      fixed: { items: [{ name: 'VPS', usd_month: 30, from: '2026-11-01', to: null, usd_period: p(7, 7) }], total_usd: p(7, 7) },
    },
    funnel: {
      steps: ['tool_view', 'draw_click', 'cards_revealed', 'reading_shown', 'save_click', 'signup_done'],
      tools: { all: { ...steps(3), signup_done: p(2, 1) }, home: steps(1), one_card: steps(0), yes_no: steps(0), love: steps(2),
        daily: steps(0), three_cards: steps(0), celtic_cross: steps(0) },
    },
    retention: {
      returning: p(4, 3),
      newcomers: { d1_7: { eligible: p(5, 2), returned: p(2, 1) }, d8_30: { eligible: p(0, 0), returned: p(0, 0) } },
      daily: { accounts: p(20, 18), guests: p(40, 30), felt: p(5, 4), guests_partial: false },
      push: { subscribed_accounts: 3, subscribed_guests: 7, enabled: p(2, 1), clicks: p(9, 8) },
      summaries: p(1, 0),
      outcomes: { yes: p(3, 2), partly: p(1, 1), no: p(0, 1) },
    },
    plus: { views: { limit: p(12, 10), diary: p(3, 3) }, waitlist: p(2, 0) },
    quality: {
      latency_ms: { first_token: { p50: p(900, 1000), p90: p(2000, 2100) }, total: { p50: p(9000, 9500), p90: p(15000, 14000) } },
      refusals: [{ category: 'cyber', now: 1, prev: 0 }],
      fallback: { fallback: p(3, 1), answered: p(120, 100) },
      redirects: { money: p(2, 1), topic: p(1, 1), person: p(0, 0), crisis: p(0, 0) },
    },
  };
}
