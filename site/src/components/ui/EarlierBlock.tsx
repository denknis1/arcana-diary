// "Earlier on this topic" (stage 8.2, spec 2026-11-28 §2): under the reader's answer, before the card links, up to three
// of the owner's earlier readings on the same topic, newest first — the date, the kind, the cards (a reversed one
// marked) and the owner's mark in the diary's own words, with "Open" to its diary entry. The API chooses them by the
// reader's own selection, so the block shows exactly what the reader could take into account; the site only draws
// it. A guest with a topic gets one line with the sign-in instead. Everything is text.
import { t } from '../../i18n';
import { analyticsEvent, sendEvent } from '../../lib/analytics';
import { entryHref, formatDate } from '../../lib/diary';
import { earlierKindKey } from '../../lib/insights';
import { pagePath } from '../../lib/routes';
import type { EarlierReading, Lang, Tool } from '../../lib/types';
import { OUTCOME_KEYS } from './DiaryList';

export function EarlierBlock({ lang, tool, earlier }: { lang: Lang; tool: Tool; earlier: EarlierReading[] }) {
  const d = t(lang);
  return (
    <section class="earlier" aria-labelledby="earlier-title">
      <h3 id="earlier-title" class="answer__label">{d.earlierTitle}</h3>
      <ul>
        {earlier.map((item) => {
          const date = formatDate(item.created_at, lang);
          const cards = item.cards.map((card) => (card.reversed ? `${card.name} (${d.reversedTag.toLowerCase()})` : card.name));
          // stage 8.3 §2: a Celtic Cross shows «10 cards» instead of ten names
          const parts = [date, d[earlierKindKey(item.kind)], item.kind === 'celtic_cross' ? d.earlierTenCards : cards.join(', ')];
          if (item.outcome) parts.push(d[OUTCOME_KEYS[item.outcome]]);
          return (
            <li key={item.id}>
              <span>{parts.join(' · ')}</span>{' '}
              <a href={entryHref(lang, item.id)} onClick={() => sendEvent(analyticsEvent('earlier_open', tool, lang))}>{d.earlierOpen}<span class="visually-hidden"> {date}</span></a>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** The guest's line: the reader remembers only for a signed-in person (sign-in lives on the diary page). */
export function EarlierGuest({ lang, tool }: { lang: Lang; tool: Tool }) {
  return (
    <p class="earlier earlier--guest">
      <a href={pagePath('diary', lang)} onClick={() => sendEvent(analyticsEvent('earlier_signin_click', tool, lang))}>{t(lang).earlierGuest}</a>
    </p>
  );
}
