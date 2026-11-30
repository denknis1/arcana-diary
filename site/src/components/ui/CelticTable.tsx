// The Celtic Cross on the table (spec 2026-11-28 stage 8.3 §2, owner decision 66): the cross — card 1 in the centre,
// card 2 across it, 3 above, 4 below, 5 on the left, 6 on the right — and the staff on its right, 7 at the bottom to 10
// at the top, each card with its number; under the table the numbers with the names of the places (and of the cards,
// once turned). The cards turn one by one as in the other spreads (NightState.revealed). With the answer
// (`answer`), each legend row is a button that scrolls to its paragraph and leaves the focus where it is, so a screen
// reader is not moved (its name is the visible row with a hidden «Go to card» before it: label in name); the transparent buttons over the cards do the same for a finger but are out of the tab order
// and the accessibility tree (tabIndex -1, aria-hidden), so the legend is the one ordered list. It fits 380 px without scrolling sideways (global.css .celtic).
import { fill, t } from '../../i18n';
import { CARD_BACK } from '../../lib/deck';
import { CROSS_PLACE, cardWithOrientation, paragraphId, positionName } from '../../lib/celtic';
import type { DrawnCard, Lang } from '../../lib/types';
import { CardArt } from './CardFace';

interface Props {
  cards: readonly DrawnCard[];
  revealed: number;
  lang: Lang;
  /** The answer is on screen: the cards lead to their paragraphs. */
  answer: boolean;
}

function scrollToParagraph(n: number) {
  const target = document.getElementById(paragraphId(n));
  if (!target) return;
  const still = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  target.scrollIntoView({ behavior: still ? 'auto' : 'smooth', block: 'start' });
}

export function CelticTable({ cards, revealed, lang, answer }: Props) {
  const d = t(lang);
  const goLabel = (card: DrawnCard, n: number) =>
    fill(d.celticGoTo, { n, position: positionName(card.position, lang) ?? '', name: cardWithOrientation(card, lang) });
  const slot = (card: DrawnCard, i: number) => {
    const n = i + 1;
    const turned = i < revealed;
    const label = goLabel(card, n);
    return (
      <div class={`celtic__card celtic__card--${n <= 6 ? CROSS_PLACE[n] : 'staff'}`} key={n}>
        <div class={turned ? 'flip is-turned' : 'flip'}>
          <div class="flip__inner">
            <div class="flip__side" aria-hidden="true"><img class="back" src={CARD_BACK} alt="" /></div>
            <div class="flip__side flip__side--face">
              {turned ? <CardArt cardId={card.card_id} name={card.name} reversed={card.reversed} lang={lang} sizes="(min-width: 900px) 72px, 52px" /> : null}
            </div>
          </div>
        </div>
        <span class="celtic__num" aria-hidden="true">{n}</span>
        {answer ? <button type="button" class="celtic__hit" aria-label={label} tabIndex={-1} aria-hidden="true" onClick={() => scrollToParagraph(n)} /> : null}
      </div>
    );
  };
  return (
    <div class="celtic">
      <div class="celtic__table" role="group" aria-label={d.celticTableLabel}>
        <div class="celtic__cross">{cards.slice(0, 6).map(slot)}</div>
        <div class="celtic__staff">{cards.slice(6, 10).map((card, i) => slot(card, i + 6))}</div>
      </div>
      <ol class="celtic__legend">
        {cards.map((card, i) => {
          const row = <><b>{i + 1}</b> {positionName(card.position, lang)}{i < revealed ? <> · {cardWithOrientation(card, lang)}</> : null}</>;
          return (
            <li key={i + 1}>
              {answer
                ? <button type="button" class="celtic__go" onClick={() => scrollToParagraph(i + 1)}><span class="visually-hidden">{d.celticGoPrefix} </span>{row}</button>
                : row}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
