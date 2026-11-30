// @vitest-environment happy-dom
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { act } from 'preact/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { sendEvent } from '../../lib/analytics';
import { CLOSED, nightReducer, type NightAction, type NightState } from '../../lib/nightRoom';
import { panelConfig, type PanelPage } from '../../lib/panel';
import { byText, cleanup, click, mount, queryText } from '../../lib/testing/dom';
import { ONE, shown } from '../../lib/testing/night';
import type { DrawnCard, Lang, ReadingCreated, Vote } from '../../lib/types';
import { NightRoom, type NightRoomProps } from './NightRoom';

function room(state: NightState, extra: Partial<NightRoomProps> = {}) {
  const noop = () => {};
  return (
    <NightRoom state={state} lang="en" config={panelConfig('one_card', 'en')} threeCards={false} question="Will it work?"
      sourceName={null} onClose={noop} onRetry={noop} onRestore={noop} onRestoreFollowup={noop} onFollowup={noop}
      onConfirmFollowup={noop} onCancelFollowup={noop} onMoreAbout={noop} onAskAnother={noop} {...extra} />
  );
}

vi.mock('../../lib/analytics', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../lib/analytics')>()), sendEvent: vi.fn(),
}));

const realScrollIntoView = Element.prototype.scrollIntoView;

afterEach(() => {
  Element.prototype.scrollIntoView = realScrollIntoView;
  cleanup();
  vi.mocked(sendEvent).mockClear();
});

describe('the night room and the diary (spec 4.4b §4)', () => {
  // L-EN-32, L-ES-26 (stage 2 matrix, owner decision 42): saving at launch is the reading's, not the Card of the Day's
  it('L-EN-32: a guest gets "Save to diary" right under the answer, the first of its actions (owner decision 41)', async () => {
    const onSave = vi.fn();
    const { root } = await mount(room(shown(ONE, { headline: 'Slow down.' }), { save: { saved: false, href: '/diary?r=r1', onSave } }));
    const actions = Array.from(root.querySelector('.night__actions')!.children).map((el) => el.className);
    expect(actions).toEqual(['btn btn--gold', 'more-cards', 'btn btn--text']); // save, the card links, ask another
    expect(root.querySelector('.night__actions')!.firstElementChild?.textContent).toBe('Save to diary');
    await click(byText(root, 'Save to diary', 'button'));
    expect(onSave).toHaveBeenCalledTimes(1);
    expect(queryText(root, 'Saved to your diary ✓')).toBeNull();
  });

  it('a signed-in person sees "Saved to your diary ✓" with the link to the entry', async () => {
    const { root } = await mount(room(shown(ONE, { headline: 'Slow down.' }), { save: { saved: true, href: '/diary?r=r1', onSave: vi.fn() } }));
    expect(byText<HTMLAnchorElement>(root, 'Saved to your diary ✓', 'a').getAttribute('href')).toBe('/diary?r=r1');
    expect(queryText(root, 'Save to diary', 'button')).toBeNull();
  });

  it('L-ES-26: «Guardar en el diario» under the Spanish answer, then «Guardada en tu diario ✓» to the entry', async () => {
    const config = panelConfig('one_card', 'es');
    const guest = await mount(room(shown({ ...ONE, lang: 'es' }, { headline: 'Despacio.' }), {
      lang: 'es', config, save: { saved: false, href: '/es/diario?r=r1', onSave: vi.fn() } }));
    expect(guest.root.querySelector('.night__actions')!.firstElementChild?.textContent).toBe('Guardar en el diario');
    guest.unmount();
    const { root } = await mount(room(shown({ ...ONE, lang: 'es' }, { headline: 'Despacio.' }), {
      lang: 'es', config, save: { saved: true, href: '/es/diario?r=r1', onSave: vi.fn() } }));
    expect(byText<HTMLAnchorElement>(root, 'Guardada en tu diario ✓', 'a').getAttribute('href')).toBe('/es/diario?r=r1');
  });

  it('shows nothing when sign-in is off; with the sheet open Escape closes the sheet, not the room', async () => {
    const off = await mount(room(shown(ONE, { headline: 'Slow down.' }), { save: null }));
    expect(queryText(off.root, 'Save to diary', 'button')).toBeNull();
    off.unmount();
    const onClose = vi.fn();
    const onCloseSheet = vi.fn();
    await mount(room(shown(ONE, { headline: 'Slow down.' }), {
      onClose, onCloseSheet, save: { saved: false, href: '/diary?r=r1', onSave: vi.fn() },
      sheet: <div class="sheet"><button type="button">Inside</button></div>,
    }));
    expect(document.querySelector('.night__top')!.hasAttribute('inert')).toBe(true); // review M15
    await act(() => {
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    });
    expect(onCloseSheet).toHaveBeenCalledTimes(1);
    expect(onClose).not.toHaveBeenCalled();
  });

  it('shows each of three yes/no cards with its own vote, icon and word, and the verdict (spec 4.5 §4)', async () => {
    const yesNo: ReadingCreated = {
      id: 'r3', lang: 'en', kind: 'yes_no', soft_line: null, remaining: 1, verdict: { value: 'yes', label: 'Yes' },
      cards: [
        { card_id: 'major-19-sun', position: 'card', reversed: false, name: 'The Sun', vote: 'yes' },
        { card_id: 'major-16-tower', position: 'card', reversed: false, name: 'The Tower', vote: 'no' },
        { card_id: 'major-17-star', position: 'card', reversed: true, name: 'The Star', vote: 'unclear' },
      ],
    };
    const state = shown(yesNo, { headline: 'Leaning yes.', card1: 'Warm.', card2: 'A jolt.', card3: 'Wait.', why: 'Two decide.' });
    const { root } = await mount(room(state, { threeCards: true, config: panelConfig('yes_no', 'en') }));
    const votes = Array.from(root.querySelectorAll('.spread__vote'));
    expect(votes.map((v) => v.textContent)).toEqual(['Yes', 'No', 'Not clear yet']);
    expect(votes.every((v) => v.querySelector('svg[aria-hidden="true"]') !== null)).toBe(true);
    expect(root.querySelector('.verdict__word')?.textContent).toBe('Yes');
    expect(root.textContent).toContain('Why: Two decide.');
    expect(root.querySelectorAll('.spread__pos')).toHaveLength(0); // no past · present · path on yes/no
  });
});

// Owner decision 38 (23.11.2026): the links under the drawn cards follow the launch rows of
// docs/research/stage2/links-{en,es}.csv — tools/site/check_links.py names this file for each row id below.
// Owner decision 41: a compact list of text links, one row per drawn card, not full-width buttons.
describe('links under the drawn cards (stage 2 matrix, owner decisions 38, 41)', () => {
  const card = (card_id: string, name: string, position: DrawnCard['position'], reversed = false, vote?: Vote): DrawnCard =>
    ({ card_id, name, position, reversed, ...(vote ? { vote } : {}) });
  const three = (lang: Lang, kind: ReadingCreated['kind'] = 'three'): ReadingCreated => ({
    id: 'r3', lang, kind, verdict: null, soft_line: null, remaining: 1, cards: lang === 'en'
      ? [card('major-18-moon', 'The Moon', 'past'), card('major-19-sun', 'The Sun', 'present'), card('major-17-star', 'The Star', 'path', true)]
      : [card('major-18-moon', 'La Luna', 'past'), card('major-19-sun', 'El Sol', 'present'), card('major-17-star', 'La Estrella', 'path', true)],
  });
  const one = (lang: Lang, kind: ReadingCreated['kind'] = 'one', verdict: ReadingCreated['verdict'] = null): ReadingCreated => ({
    id: 'r1', lang, kind, verdict, soft_line: null, remaining: 1,
    cards: [card('major-18-moon', lang === 'en' ? 'The Moon' : 'La Luna', 'card')],
  });
  const mountRoom = (reading: ReadingCreated, lang: Lang, page: PanelPage) => mount(room(shown(reading, { headline: 'Slow down.' }), {
    lang, config: panelConfig(page, lang, page === 'card' ? 'major-18-moon' : null), threeCards: reading.cards.length === 3,
  }));
  const links = async (reading: ReadingCreated, lang: Lang, page: PanelPage) => {
    const { root } = await mountRoom(reading, lang, page);
    expect(root.querySelectorAll('.more-cards a.btn')).toHaveLength(0); // text links, no pill buttons
    return Array.from(root.querySelectorAll<HTMLAnchorElement>('.more-cards a'))
      .map((a) => [a.getAttribute('href'), a.textContent]);
  };
  const rows = async (reading: ReadingCreated, lang: Lang, page: PanelPage) => {
    const { root } = await mountRoom(reading, lang, page);
    return Array.from(root.querySelectorAll('.more-cards li')).map((li) => li.textContent);
  };
  const EN_THREE = [['/cards/the-moon', 'The Moon — full meaning'], ['/cards/the-sun', 'The Sun — full meaning'],
    ['/cards/the-star', 'The Star — full meaning']];
  const ES_THREE = [['/es/cartas/la-luna', 'La Luna — significado completo'], ['/es/cartas/el-sol', 'El Sol — significado completo'],
    ['/es/cartas/la-estrella', 'La Estrella — significado completo']];

  it('L-EN-01: the English home (three cards) — "{card_name} — full meaning" under each card', async () => {
    expect(await links(three('en'), 'en', 'home')).toEqual(EN_THREE);
  });

  it('L-EN-02: one card — "{card_name} — full meaning"', async () => {
    expect(await links(one('en'), 'en', 'one_card')).toEqual([['/cards/the-moon', 'The Moon — full meaning']]);
  });

  it('L-EN-03: the love reading — "{card_name} — full meaning" to the card page (#love is L-EN-22, V1.1)', async () => {
    expect(await links(three('en'), 'en', 'love')).toEqual(EN_THREE);
  });

  it('L-EN-31: yes or no, one card and three — "{card_name} — full meaning"', async () => {
    expect(await links(one('en', 'yes_no', { value: 'unclear', label: 'Not clear yet' }), 'en', 'yes_no'))
      .toEqual([['/cards/the-moon', 'The Moon — full meaning']]);
    expect(await links({ ...three('en', 'yes_no'), verdict: { value: 'yes', label: 'Yes' } }, 'en', 'yes_no')).toEqual(EN_THREE);
  });

  it('L-ES-01: the Spanish home, three cards and one (#una-carta) — "{card_name} — significado completo"', async () => {
    expect(await links(three('es'), 'es', 'home')).toEqual(ES_THREE);
    expect(await links(one('es'), 'es', 'home')).toEqual([['/es/cartas/la-luna', 'La Luna — significado completo']]);
  });

  it('L-ES-02: the three-card spread — "{card_name} — significado completo"', async () => {
    expect(await links(three('es'), 'es', 'three_cards')).toEqual(ES_THREE);
  });

  it('L-ES-03, L-ES-23: the love reading — "{card_name} en el amor" to #amor · "significado completo", one row a card', async () => {
    expect(await links(three('es'), 'es', 'love')).toEqual([
      ['/es/cartas/la-luna#amor', 'La Luna en el amor'], ['/es/cartas/la-luna', 'significado completo'],
      ['/es/cartas/el-sol#amor', 'El Sol en el amor'], ['/es/cartas/el-sol', 'significado completo'],
      ['/es/cartas/la-estrella#amor', 'La Estrella en el amor'], ['/es/cartas/la-estrella', 'significado completo'],
    ]);
    expect(await rows(three('es'), 'es', 'love')).toEqual(['La Luna en el amor · significado completo',
      'El Sol en el amor · significado completo', 'La Estrella en el amor · significado completo']);
  });

  it('L-ES-04: sí o no — "Por qué {card_name} dice {verdict}" to #si-o-no, each card with its own vote', async () => {
    // a card that says "not clear yet" asks the short question (owner decision 41)
    expect(await links(one('es', 'yes_no', { value: 'unclear', label: 'Todavía no está claro' }), 'es', 'yes_no'))
      .toEqual([['/es/cartas/la-luna#si-o-no', '¿Por qué La Luna?']]);
    const votes: ReadingCreated = {
      id: 'r3', lang: 'es', kind: 'yes_no', soft_line: null, remaining: 1, verdict: { value: 'yes', label: 'Sí' },
      cards: [card('major-19-sun', 'El Sol', 'card', false, 'yes'), card('major-16-tower', 'La Torre', 'card', false, 'no'),
        card('major-17-star', 'La Estrella', 'card', true, 'unclear')],
    };
    expect(await links(votes, 'es', 'yes_no')).toEqual([
      ['/es/cartas/el-sol#si-o-no', 'Por qué El Sol dice sí'], ['/es/cartas/la-torre#si-o-no', 'Por qué La Torre dice no'],
      ['/es/cartas/la-estrella#si-o-no', '¿Por qué La Estrella?'],
    ]);
  });

  it('L-ES-04 without a verdict (health, legal, safety, another person): no yes or no, the full meaning instead', async () => {
    // the API gives no verdict and no votes; the rule of the deck would say "sí" for El Sol — the link must not
    const sun: ReadingCreated = { ...one('es', 'yes_no'), cards: [card('major-19-sun', 'El Sol', 'card')] };
    expect(await links(sun, 'es', 'yes_no')).toEqual([['/es/cartas/el-sol', 'El Sol — significado completo']]);
    expect(await links({ ...three('es', 'yes_no'), verdict: null }, 'es', 'yes_no')).toEqual(ES_THREE);
    expect(await links({ ...sun, lang: 'en', cards: [card('major-19-sun', 'The Sun', 'card')] }, 'en', 'yes_no'))
      .toEqual([['/cards/the-sun', 'The Sun — full meaning']]);
  });

  it('shows no link to the card of the card page itself (it would reload the page and close the reading)', async () => {
    expect(await links(one('en', 'card_page'), 'en', 'card')).toEqual([]);
    expect(await links(one('es', 'card_page'), 'es', 'card')).toEqual([]);
  });
});

// Stage 8.2 §2: "Earlier on this topic" under the answer, before the card links; a guest's one line to sign in
describe('earlier readings on the same topic (stage 8.2 §2)', () => {
  const MOON: DrawnCard = { card_id: 'major-18-moon', name: 'The Moon', position: 'past', reversed: true };
  const SUN: DrawnCard = { card_id: 'major-19-sun', name: 'The Sun', position: 'card', reversed: false };
  const love = (earlier: ReadingCreated['earlier']): ReadingCreated => ({
    id: 'r9', lang: 'en', kind: 'three', verdict: null, soft_line: null, remaining: 1, earlier,
    cards: [{ ...MOON, reversed: false }, { ...SUN, position: 'present' }, { ...MOON, position: 'path' }],
  });
  const EARLIER = [
    { id: 'e2', created_at: '2026-11-12T18:00:00Z', kind: 'yes_no' as const, cards: [SUN], outcome: 'partly' as const },
    { id: 'e1', created_at: '2026-11-02T18:00:00Z', kind: 'three' as const, cards: [MOON, SUN], outcome: null },
  ];
  const mountLove = (reading: ReadingCreated, saved: boolean | null) => mount(room(shown(reading, { headline: 'Open up.' }), {
    config: panelConfig('love', 'en'), threeCards: true,
    save: saved === null ? null : { saved, href: '/diary?r=r9', onSave: vi.fn() },
  }));

  it('lists the earlier readings with date, kind, cards, the mark and "Open", between Save and the card links', async () => {
    const { root } = await mountLove(love(EARLIER), true);
    const actions = Array.from(root.querySelector('.night__actions')!.children).map((el) => el.className);
    expect(actions.slice(0, 3)).toEqual(['saved-mark', 'earlier', 'more-cards']);
    const block = root.querySelector('.earlier')!;
    expect(block.querySelector('h3')!.textContent).toBe('Earlier on this topic');
    const rows = Array.from(block.querySelectorAll('li > span')).map((span) => span.textContent);
    expect(rows).toEqual(['12 November 2026 · Yes or no · The Sun · Partly',
      '2 November 2026 · Three cards · The Moon (reversed), The Sun']);
    const links = Array.from(block.querySelectorAll<HTMLAnchorElement>('a'));
    expect(links.map((a) => [a.getAttribute('href'), a.textContent])).toEqual([
      ['/diary?r=e2', 'Open 12 November 2026'], ['/diary?r=e1', 'Open 2 November 2026']]);
    expect(block.querySelector('a .visually-hidden')!.textContent).toBe(' 12 November 2026');
  });

  it('no earlier readings, no block; a guest on a tool with a topic gets the sign-in line', async () => {
    const signedIn = await mountLove(love([]), true);
    expect(signedIn.root.querySelector('.earlier')).toBeNull();
    signedIn.unmount();
    const guest = await mountLove(love(undefined), false);
    const line = guest.root.querySelector<HTMLAnchorElement>('.earlier--guest a')!;
    expect([line.getAttribute('href'), line.textContent]).toEqual(['/diary',
      'Sign in and the reader will remember your readings on this topic']);
    guest.unmount();
    const off = await mountLove(love(undefined), null); // sign-in is off: no line
    expect(off.root.querySelector('.earlier')).toBeNull();
  });

  it('a tool without a topic never shows the guest line; Spanish uses the diary words', async () => {
    const { root, unmount } = await mount(room(shown(ONE, { headline: 'Slow down.' }), { save: { saved: false, href: '/diary?r=r1', onSave: vi.fn() } }));
    expect(root.querySelector('.earlier')).toBeNull();
    unmount();
    const es = await mount(room(shown({ ...love([{ ...EARLIER[0], cards: [{ ...SUN, name: 'El Sol' }] }]), lang: 'es' }, { headline: 'Ábrete.' }), {
      lang: 'es', config: panelConfig('love', 'es'), threeCards: true, save: { saved: true, href: '/es/diario?r=r9', onSave: vi.fn() } }));
    expect(es.root.querySelector('.earlier h3')!.textContent).toBe('Antes sobre este tema');
    expect(es.root.querySelector('.earlier li > span')!.textContent).toBe('12 de noviembre de 2026 · Sí o no · El Sol · En parte');
    expect(es.root.querySelector('.earlier a')!.getAttribute('href')).toBe('/es/diario?r=e2');
  });
  it('"Open" sends earlier_open and the guest line sends earlier_signin_click: the tool, no params, navigation not stopped', async () => {
    const signedIn = await mountLove(love(EARLIER), true);
    const open = signedIn.root.querySelector<HTMLAnchorElement>('.earlier a')!;
    const opened = new MouseEvent('click', { bubbles: true, cancelable: true });
    await act(() => { open.dispatchEvent(opened); });
    expect(opened.defaultPrevented).toBe(false);
    expect(vi.mocked(sendEvent).mock.calls.map(([e]) => e)).toEqual([
      { name: 'earlier_open', tool: 'love', lang: 'en', params: {} }]);
    signedIn.unmount();
    vi.mocked(sendEvent).mockClear();
    const guest = await mountLove(love(undefined), false);
    const line = guest.root.querySelector<HTMLAnchorElement>('.earlier--guest a')!;
    const clicked = new MouseEvent('click', { bubbles: true, cancelable: true });
    await act(() => { line.dispatchEvent(clicked); });
    expect(clicked.defaultPrevented).toBe(false);
    expect(vi.mocked(sendEvent).mock.calls.map(([e]) => e)).toEqual([
      { name: 'earlier_signin_click', tool: 'love', lang: 'en', params: {} }]);
  });
});

// Stage 8.3 §2: a Celtic Cross in «Earlier on this topic» shows «10 cards» instead of ten names
describe('an earlier Celtic Cross (stage 8.3 §2)', () => {
  it('an earlier Celtic Cross shows «10 cards», not ten names', async () => {
    const earlier = [{ id: 'e3', created_at: '2026-11-20T18:00:00Z', kind: 'celtic_cross' as const,
      cards: Array.from({ length: 10 }, (_, i) => ({ card_id: 'major-18-moon', name: 'The Moon', position: 'card' as const,
        reversed: i === 1 })), outcome: null }];
    const reading: ReadingCreated = { id: 'r9', lang: 'en', kind: 'three', verdict: null, soft_line: null, remaining: 1,
      earlier, cards: [{ card_id: 'major-18-moon', name: 'The Moon', position: 'past', reversed: false }] };
    const { root } = await mount(room(shown(reading, { headline: 'Open up.' }), { config: panelConfig('love', 'en'), threeCards: true,
      save: { saved: true, href: '/diary?r=r9', onSave: vi.fn() } }));
    expect(root.querySelector('.earlier li > span')!.textContent).toBe('20 November 2026 · Celtic Cross · 10 cards');
  });
});


// Stage 8.3 §2 (owner decision 66): the Celtic Cross lies as a cross and a staff, numbered; each paragraph is under its
// number and place; a card on the table scrolls to its paragraph and leaves the focus where it is
describe('the Celtic Cross (stage 8.3 §2)', () => {
  const PLACES = ['present', 'challenge', 'crown', 'foundation', 'recent_past', 'near_future', 'self', 'environment',
    'hopes_fears', 'outcome'] as const;
  const IDS = ['major-18-moon', 'major-16-tower', 'major-19-sun', 'pentacles-04-four', 'cups-05-five', 'wands-03-three',
    'major-08-strength', 'swords-04-four', 'major-17-star', 'major-21-world'];
  const EN = ['The Moon', 'The Tower', 'The Sun', 'Four of Pentacles', 'Five of Cups', 'Three of Wands', 'Strength',
    'Four of Swords', 'The Star', 'The World'];
  const ES = ['La Luna', 'La Torre', 'El Sol', 'Cuatro de Oros', 'Cinco de Copas', 'Tres de Bastos', 'La Fuerza',
    'Cuatro de Espadas', 'La Estrella', 'El Mundo'];
  const cross = (lang: Lang): ReadingCreated => ({
    id: 'rc', lang, kind: 'celtic_cross', verdict: null, soft_line: null, remaining: 1,
    cards: PLACES.map((position, i) => ({ card_id: IDS[i], position, reversed: i === 1, name: (lang === 'en' ? EN : ES)[i] })),
  });
  const sections = Object.fromEntries([['headline', 'Ten cards, one story.'],
    ...PLACES.map((_, i) => [`card${i + 1}`, `Paragraph ${i + 1}.`]), ['synthesis', 'Together.'], ['step', 'Write it down.']]);
  const mountCross = (lang: Lang, question = 'What do I need to see?') => mount(room(shown(cross(lang), sections), {
    lang, config: panelConfig('celtic_cross', lang), question }));

  it('lays the cross 1–6 and the staff 7–10, numbered, with the places named under the table', async () => {
    const { root } = await mountCross('en');
    const cross1 = Array.from(root.querySelectorAll('.celtic__cross .celtic__card')).map((el) => el.className);
    expect(cross1).toEqual(['celtic__card celtic__card--center', 'celtic__card celtic__card--across',
      'celtic__card celtic__card--top', 'celtic__card celtic__card--bottom', 'celtic__card celtic__card--left',
      'celtic__card celtic__card--right']);
    expect(root.querySelectorAll('.celtic__staff .celtic__card')).toHaveLength(4);
    expect(Array.from(root.querySelectorAll('.celtic__num')).map((n) => n.textContent)).toEqual(
      ['1', '2', '3', '4', '5', '6', '7', '8', '9', '10']);
    // the visible row, without the hidden «Go to card» before it
    const legend = Array.from(root.querySelectorAll('.celtic__legend li')).map((li) => li.textContent!.replace('Go to card ', ''));
    expect(legend[0]).toBe('1 Present · The Moon');
    expect(legend[1]).toBe('2 Challenge · The Tower, reversed');
    expect(legend[9]).toBe('10 Outcome · The World');
    expect(root.querySelector('.spread')).toBeNull(); // not the row of the other spreads
  });

  it('puts each paragraph under its number and place, and the soft line under the headline', async () => {
    const { root } = await mountCross('en');
    const labels = Array.from(root.querySelectorAll('.night__text .answer__label')).map((l) => l.textContent);
    expect(labels.slice(0, 10)).toEqual(['1. Present · The Moon', '2. Challenge · The Tower, reversed', '3. Crown · The Sun',
      '4. Foundation · Four of Pentacles', '5. Recent past · Five of Cups', '6. Near future · Three of Wands',
      '7. You · Strength', '8. Environment · Four of Swords', '9. Hopes and fears · The Star', '10. Outcome · The World']);
    expect(root.querySelector('#celtic-card-10 .answer__text')!.textContent).toBe('Paragraph 10.');
    expect(byText(root, 'This reads your cards, not your future.').className).toBe('answer__soft');
    expect(root.querySelector('.answer__synthesis')!.textContent).toBe('Together.');
  });

  const spyScroll = () => {
    const scrolled: string[] = [];
    Element.prototype.scrollIntoView = function scrollIntoView(this: Element) { scrolled.push(this.id); };
    return scrolled;
  };

  it('a card on the table scrolls to its paragraph and leaves the focus where it is', async () => {
    const { root } = await mountCross('en');
    const scrolled = spyScroll();
    const tower = root.querySelector<HTMLButtonElement>('.celtic__card--across .celtic__hit')!;
    expect(tower.getAttribute('aria-label')).toBe('Go to card 2: Challenge, The Tower, reversed');
    const field = document.createElement('input');
    document.body.append(field);
    field.focus();
    const focused = vi.spyOn(HTMLElement.prototype, 'focus');
    await click(tower);
    expect(scrolled).toEqual(['celtic-card-2']);
    expect(document.activeElement).toBe(field);
    expect(focused).not.toHaveBeenCalled();
    focused.mockRestore();
    field.remove();
    expect(root.querySelectorAll('.celtic__hit')).toHaveLength(10);
  });

  it('the table buttons are for a finger only: out of the tab order and the accessibility tree', async () => {
    const { root } = await mountCross('en');
    for (const hit of Array.from(root.querySelectorAll('.celtic__hit'))) {
      expect(hit.getAttribute('tabindex')).toBe('-1');
      expect(hit.getAttribute('aria-hidden')).toBe('true');
    }
  });

  it('the legend rows are buttons only once the answer is there, and plain text before', async () => {
    const { root } = await mountCross('en');
    const rows = Array.from(root.querySelectorAll('.celtic__legend li'));
    expect(rows).toHaveLength(10);
    for (const row of rows) expect(row.firstElementChild?.tagName).toBe('BUTTON');
    expect(root.querySelectorAll('.celtic__legend button[type="button"]')).toHaveLength(10);
    const first = root.querySelector('.celtic__legend li button')!;
    expect(first.hasAttribute('aria-label')).toBe(false); // label in name: the visible row is the name
    expect(first.querySelector('.visually-hidden')!.textContent).toBe('Go to card ');
    expect(first.textContent).toBe('Go to card 1 Present · The Moon');

    const dealing = [{ type: 'open' }, { type: 'created', reading: cross('en'), reducedMotion: false }] as NightAction[];
    const { root: early } = await mount(room(dealing.reduce(nightReducer, CLOSED), { config: panelConfig('celtic_cross', 'en'), question: '' }));
    expect(early.querySelectorAll('.celtic__legend li')).toHaveLength(10);
    expect(early.querySelectorAll('.celtic__legend button')).toHaveLength(0);
  });

  it('the Spanish legend button carries the hidden «Ir a la carta» before its visible row', async () => {
    const { root } = await mountCross('es');
    const first = root.querySelector('.celtic__legend li button')!;
    expect(first.hasAttribute('aria-label')).toBe(false);
    expect(first.textContent).toMatch(/^Ir a la carta 1 Presente · La Luna/);
  });

  it('a legend row scrolls to its paragraph, without moving the focus: card 1 and card 2', async () => {
    const { root } = await mountCross('en');
    const scrolled = spyScroll();
    const field = document.createElement('input');
    document.body.append(field);
    field.focus();
    const focused = vi.spyOn(HTMLElement.prototype, 'focus');
    const buttons = root.querySelectorAll<HTMLButtonElement>('.celtic__legend button');
    await click(buttons[0]);
    await click(buttons[1]);
    expect(scrolled).toEqual(['celtic-card-1', 'celtic-card-2']);
    expect(buttons[1].textContent).toBe('Go to card 2 Challenge · The Tower, reversed');
    expect(root.querySelector('.celtic__card--across .celtic__hit')!.getAttribute('aria-label')).toBe('Go to card 2: Challenge, The Tower, reversed');
    expect(document.activeElement).toBe(field);
    expect(focused).not.toHaveBeenCalled();
    focused.mockRestore();
    field.remove();
  });

  it('card 1 stays above card 2 where they overlap: its hit button outranks card 2, and card 1 has no stacking context', () => {
    const css = readFileSync(resolve(__dirname, '../../styles/global.css'), 'utf8');
    const z = (selector: string) => {
      const rule = css.split('\n').find((line) => line.startsWith(`${selector} {`)) ?? '';
      return rule.match(/z-index:\s*([\w-]+)/)?.[1];
    };
    expect(z('.celtic__card--across')).toBe('1');
    expect(z('.celtic__card--center')).toBe('auto'); // so its hit button (z 3) joins card 2's level, not card 1's own
    expect(Number(z('.celtic__hit'))).toBeGreaterThan(Number(z('.celtic__card--across')));
  });

  it('while the cards are dealt the table has no buttons and the title is the question', async () => {
    const dealing = [{ type: 'open' }, { type: 'created', reading: cross('en'), reducedMotion: false }] as NightAction[];
    const state = dealing.reduce(nightReducer, CLOSED);
    const { root } = await mount(room(state, { config: panelConfig('celtic_cross', 'en'), question: '' }));
    expect(root.querySelectorAll('.celtic__card')).toHaveLength(10);
    expect(root.querySelectorAll('.celtic__hit')).toHaveLength(0);
    expect(root.querySelector('#night-title')!.textContent).toBe('Your Celtic Cross for right now');
    expect(root.querySelector('.night__status')!.textContent).toBe('Your ten cards are on the table. They turn over one by one.');
  });

  it('L-EN-41: under the English Celtic Cross — "{card_name} — full meaning" for each of the ten cards', async () => {
    const { root } = await mountCross('en');
    const rows = Array.from(root.querySelectorAll<HTMLAnchorElement>('.more-cards a')).map((a) => [a.getAttribute('href'), a.textContent]);
    expect(rows).toHaveLength(10);
    expect(rows[0]).toEqual(['/cards/the-moon', 'The Moon — full meaning']);
    expect(rows[9]).toEqual(['/cards/the-world', 'The World — full meaning']);
    expect(root.querySelector('#more-cards-label')!.textContent).toBe('More about these cards');
  });

  it('L-ES-35: bajo la cruz celta — "{card_name} — significado completo", in Spanish places', async () => {
    const { root } = await mountCross('es', '¿Qué necesito ver?');
    const rows = Array.from(root.querySelectorAll<HTMLAnchorElement>('.more-cards a')).map((a) => [a.getAttribute('href'), a.textContent]);
    expect(rows[0]).toEqual(['/es/cartas/la-luna', 'La Luna — significado completo']);
    expect(rows).toHaveLength(10);
    const labels = Array.from(root.querySelectorAll('.night__text .answer__label')).map((l) => l.textContent);
    expect(labels[1]).toBe('2. Desafío · La Torre, al revés');
    expect(labels[6]).toBe('7. Tú · La Fuerza');
    expect(byText(root, 'Esto lee tus cartas, no tu futuro.').className).toBe('answer__soft');
  });

});


// Owner decision 71: a Celtic Cross with a picked topic has «Earlier on this topic», or the guest's sign-in line
describe('a Celtic Cross with a topic (stage 8.3, decision 71)', () => {
  const tenCards = (name: string): DrawnCard[] => ['present', 'challenge', 'crown', 'foundation', 'recent_past', 'near_future',
    'self', 'environment', 'hopes_fears', 'outcome'].map((position) => ({ card_id: 'major-18-moon', name, reversed: false,
    position: position as DrawnCard['position'] }));
  const withTopic = (earlier: ReadingCreated['earlier'], topic: ReadingCreated['topic']): ReadingCreated => ({
    id: 'rt', lang: 'en', kind: 'celtic_cross', verdict: null, soft_line: null, remaining: 1, earlier, topic,
    cards: tenCards('The Moon') });

  it('shows the earlier readings on its topic, a cross as «Celtic Cross · 10 cards»', async () => {
    const earlier = [{ id: 'e9', created_at: '2026-11-21T18:00:00Z', kind: 'celtic_cross' as const, cards: tenCards('The Moon'),
      outcome: 'partly' as const }];
    const { root } = await mount(room(shown(withTopic(earlier, 'work'), { headline: 'Ten.' }), {
      config: panelConfig('celtic_cross', 'en'), save: { saved: true, href: '/diary?r=rt', onSave: vi.fn() } }));
    expect(root.querySelector('.earlier li > span')!.textContent).toBe('21 November 2026 · Celtic Cross · 10 cards · Partly');
  });

  it('gives a guest the sign-in line only when a topic was picked', async () => {
    const save = { saved: false, href: '/diary?r=rt', onSave: vi.fn() };
    const picked = await mount(room(shown(withTopic(undefined, 'love'), { headline: 'Ten.' }), { config: panelConfig('celtic_cross', 'en'), save }));
    expect(picked.root.querySelector('.earlier--guest a')!.textContent).toBe('Sign in and the reader will remember your readings on this topic');
    picked.unmount();
    const none = await mount(room(shown(withTopic(undefined, null), { headline: 'Ten.' }), { config: panelConfig('celtic_cross', 'en'), save }));
    expect(none.root.querySelector('.earlier')).toBeNull();
  });
});
