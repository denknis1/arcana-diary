// The Celtic Cross on the site (spec 2026-11-28 stage 8.3 §2, §3; owner decisions 63, 66, 68): Waite's ten places in
// his order, their names, where each card lies on the table (the cross 1–6, the staff 7–10 from the bottom up) and the
// label above each paragraph of the answer ("2. Challenge · The Tower"). The API draws the cards in this order.
import { t, type DictKey } from '../i18n';
import type { DrawnCard, Lang, Position } from './types';

export const CELTIC_COUNT = 10;

/** Every position's name in the dictionary; a single card and a yes/no card have none. */
export const POSITION_KEYS: Readonly<Record<Position, DictKey | null>> = {
  past: 'posPast', present: 'posPresent', path: 'posPath', card: null,
  challenge: 'posChallenge', crown: 'posCrown', foundation: 'posFoundation', recent_past: 'posRecentPast',
  near_future: 'posNearFuture', self: 'posSelf', environment: 'posEnvironment', hopes_fears: 'posHopesFears',
  outcome: 'posOutcome',
};

/** Where card n (1–10) lies: the cross on a 3 × 3 grid — 1 in the centre with 2 across it, 3 above, 4 below, 5 on
 * the left, 6 on the right — and the staff to its right, 7 at the bottom and 10 at the top. */
export const CROSS_PLACE: Readonly<Record<number, string>> = {
  1: 'center', 2: 'across', 3: 'top', 4: 'bottom', 5: 'left', 6: 'right',
};

export function isCeltic(cards: readonly unknown[]): boolean {
  return cards.length === CELTIC_COUNT;
}

/** The position's name, or null (a single card, a yes/no card). */
export function positionName(position: Position, lang: Lang): string | null {
  const key = POSITION_KEYS[position];
  return key ? t(lang)[key] : null;
}

/** "The Tower" or "The Tower, reversed". */
export function cardWithOrientation(card: Pick<DrawnCard, 'name' | 'reversed'>, lang: Lang): string {
  return card.reversed ? `${card.name}, ${t(lang).reversedTag.toLowerCase()}` : card.name;
}

/** The label above a card's paragraph: "Present · The Moon"; in the Celtic Cross with its number,
 * "2. Challenge · The Tower, reversed" (spec §2: each paragraph under its number and place). */
export function cardLabel(card: DrawnCard, lang: Lang, n?: number): string {
  const name = cardWithOrientation(card, lang);
  const position = positionName(card.position, lang);
  const label = position ? `${position} · ${name}` : name;
  return n === undefined ? label : `${n}. ${label}`;
}

/** The id of card n's paragraph in the answer: a card on the table scrolls to it. */
export function paragraphId(n: number): string {
  return `celtic-card-${n}`;
}
