// The Insights tab for a guest (stage 8.2 §3): an example of what the tab shows — marked as an example, with made-up
// numbers and no links — then the diary's sign-in block (DiaryIsland). Counts the view (insights_view, signed out).
import { useEffect } from 'preact/hooks';
import { fill, t } from '../../i18n';
import { analyticsEvent, sendEvent } from '../../lib/analytics';
import { cardById, cardName } from '../../lib/deck';
import { OUTCOMES } from '../../lib/insights';
import type { Lang } from '../../lib/types';
import { OUTCOME_KEYS } from './DiaryList';
import { Bar } from './InsightsView';

const EXAMPLE = { marked: 12, yes: 5, partly: 4, no: 3 };
const EXAMPLE_TOP: Array<[string, number]> = [['major-18-moon', 4], ['cups-02-two', 3], ['major-17-star', 2]];

export function InsightsTeaser({ lang }: { lang: Lang }) {
  const d = t(lang);
  useEffect(() => { sendEvent(analyticsEvent('insights_view', null, lang, { signed_in: false })); }, []);
  return (
    <section class="insights insights--example" aria-labelledby="ins-example">
      <h2 id="ins-example" class="h2">{d.insightsGuestTitle}</h2>
      <p class="eyebrow">{d.insightsExample}</p>
      <p>{fill(d.insightsMarked, { n: EXAMPLE.marked, yes: EXAMPLE.yes, partly: EXAMPLE.partly, no: EXAMPLE.no })}</p>
      <Bar counts={EXAMPLE} order={OUTCOMES} part="bar__outcome"
        label={(key, percent) => `${d[OUTCOME_KEYS[key]]} ${percent}%`} />
      <p class="small">{d.insightsDisclaimer}</p>
      <h3>{d.insightsCardsTitle}</h3>
      <ol class="insights__top">
        {EXAMPLE_TOP.map(([id, count]) => <li key={id}>{cardName(cardById(id)!, lang)} ×{count}</li>)}
      </ol>
      <p>{fill(d.insightsReversed, { n: 6, m: 21 })}</p>
    </section>
  );
}
