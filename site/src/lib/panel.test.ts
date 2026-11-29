import { describe, expect, it } from 'vitest';
import { t } from '../i18n';
import {
  buildCreateBody, QUESTION_MAX, TOPIC_CHOICES, cleanQuestion, cardsFor, drawLabelKey, initialKind, panelConfig, situationKey, toolFor,
  topicKey,
} from './panel';
import { SITUATIONS } from './types';

describe('panelConfig', () => {
  it('draws three cards on the Spanish 3 cartas page, counted as the three_cards tool (spec stage 6 §5)', () => {
    const config = panelConfig('three_cards', 'es');
    expect([config.tool, config.kind, config.countToggle, config.entry, config.placeholderKey]).toEqual([
      'three_cards', 'three', false, 'tool', 'homePlaceholder']);
    expect(drawLabelKey(config, 'three')).toBe('drawThree');
    expect(toolFor(config, 'three')).toBe('three_cards');
    expect(buildCreateBody(config, { kind: 'three', question: '', situation: null, tz: undefined })).toEqual({
      lang: 'es', kind: 'three' });
  });
  it('draws three cards on the home pages, with the 1 / 3 toggle only in Spanish', () => {
    expect(panelConfig('home', 'en')).toMatchObject({ tool: 'home', kind: 'three', countToggle: false });
    expect(panelConfig('home', 'es')).toMatchObject({ tool: 'home', kind: 'three', countToggle: true });
  });

  it('sets up one card, yes/no, love and the card page', () => {
    expect(panelConfig('one_card', 'en')).toMatchObject({ tool: 'one_card', kind: 'one' });
    expect(panelConfig('yes_no', 'es')).toMatchObject({ tool: 'yes_no', kind: 'yes_no', labelKey: 'yesNoLabel' });
    expect(panelConfig('love', 'en')).toMatchObject({ tool: 'love', kind: 'three', topic: 'love', situations: true });
    expect(panelConfig('card', 'en', 'major-18-moon')).toMatchObject({
      tool: 'one_card', entry: 'card_page', kind: 'card_page', cardId: 'major-18-moon',
    });
  });

  it('counts one card on the Spanish home as the one-card tool', () => {
    expect(toolFor(panelConfig('home', 'es'), 'one')).toBe('one_card');
    expect(toolFor(panelConfig('home', 'es'), 'three')).toBe('home');
    expect(toolFor(panelConfig('card', 'en', 'x'), 'card_page')).toBe('one_card');
    expect(toolFor(panelConfig('yes_no', 'en'), 'yes_no')).toBe('yes_no');
  });

  it('starts the Spanish home with one card at #una-carta', () => {
    expect(initialKind(panelConfig('home', 'es'), '#una-carta')).toBe('one');
    expect(initialKind(panelConfig('home', 'es'), '')).toBe('three');
    expect(initialKind(panelConfig('home', 'en'), '#una-carta')).toBe('three');
  });
});

describe('draw button', () => {
  it('says what happens', () => {
    expect(t('en')[drawLabelKey(panelConfig('home', 'en'), 'three')]).toBe('Draw three cards');
    expect(t('es')[drawLabelKey(panelConfig('home', 'es'), 'one')]).toBe('Saca una carta');
    expect(t('en')[drawLabelKey(panelConfig('yes_no', 'en'), 'yes_no')]).toBe('Draw a card');
    expect(t('en')[drawLabelKey(panelConfig('love', 'en'), 'three')]).toBe('Draw for love');
    expect(t('es')[drawLabelKey(panelConfig('card', 'es', 'x'), 'card_page')]).toBe('Saca una carta para tu pregunta');
    expect(cardsFor('three')).toBe(3);
    expect(cardsFor('yes_no')).toBe(1);
  });

  it('follows the yes/no toggle (spec 4.5 §4)', () => {
    const yesNo = panelConfig('yes_no', 'en');
    expect(yesNo.yesNoCount).toBe(true);
    expect(t('en')[drawLabelKey(yesNo, 'yes_no', 3)]).toBe('Draw three cards');
    expect(t('es')[drawLabelKey(panelConfig('yes_no', 'es'), 'yes_no', 3)]).toBe('Saca tres cartas');
    expect(t('en')[drawLabelKey(yesNo, 'yes_no', 1)]).toBe('Draw a card');
    expect([cardsFor('yes_no', 3), cardsFor('yes_no', 1), cardsFor('one', 3)]).toEqual([3, 1, 1]);
    expect(panelConfig('home', 'es').yesNoCount).toBe(false);
  });
});

describe('buildCreateBody', () => {
  it('sends only what was given, the question trimmed and cut to 500', () => {
    expect(buildCreateBody(panelConfig('home', 'en'), { kind: 'three', question: '   ', situation: null, tz: undefined }))
      .toEqual({ lang: 'en', kind: 'three' });
    const long = 'a'.repeat(600);
    expect(buildCreateBody(panelConfig('one_card', 'es'), { kind: 'one', question: ` ${long} `, situation: null, tz: 'America/Bogota' }))
      .toEqual({ lang: 'es', kind: 'one', question: 'a'.repeat(500), tz: 'America/Bogota' });
  });

  it('adds the love topic and situation, and the card of a card page', () => {
    expect(buildCreateBody(panelConfig('love', 'en'), { kind: 'three', question: 'Closer?', situation: 'after_breakup', tz: 'UTC' }))
      .toEqual({ lang: 'en', kind: 'three', question: 'Closer?', topic: 'love', situation: 'after_breakup', tz: 'UTC' });
    expect(buildCreateBody(panelConfig('love', 'en'), { kind: 'three', question: '', situation: null, tz: undefined }))
      .toEqual({ lang: 'en', kind: 'three', topic: 'love' });
    expect(buildCreateBody(panelConfig('card', 'en', 'major-18-moon'), { kind: 'card_page', question: '', situation: null, tz: undefined }))
      .toEqual({ lang: 'en', kind: 'card_page', card_id: 'major-18-moon' });
  });

  it('sends the yes/no count, one by default, and no count elsewhere', () => {
    const yesNo = panelConfig('yes_no', 'es');
    expect(buildCreateBody(yesNo, { kind: 'yes_no', question: '¿Me cambio?', situation: null, tz: 'UTC', count: 3 }))
      .toEqual({ lang: 'es', kind: 'yes_no', count: 3, question: '¿Me cambio?', tz: 'UTC' });
    expect(buildCreateBody(yesNo, { kind: 'yes_no', question: '', situation: null, tz: undefined }))
      .toEqual({ lang: 'es', kind: 'yes_no', count: 1 });
    expect(buildCreateBody(panelConfig('home', 'en'), { kind: 'three', question: '', situation: null, tz: undefined, count: 3 }))
      .toEqual({ lang: 'en', kind: 'three' });
  });

  it('names the four love situations of stage 3', () => {
    expect(SITUATIONS.map((s) => t('en')[situationKey(s)])).toEqual(['Single', 'In a relationship', 'After a breakup', "It's complicated"]);
  });
});

describe('cleanQuestion', () => {
  it('cuts by code points, never splitting an emoji', () => {
    const q = 'a'.repeat(QUESTION_MAX - 1) + '😀' + 'tail';
    const out = cleanQuestion(q);
    expect(Array.from(out)).toHaveLength(QUESTION_MAX);
    expect(out.endsWith('😀')).toBe(true);
  });
});

describe('the Celtic Cross panel (stage 8.3 §2)', () => {
  it('lays out ten cards with its own button, topic buttons (none picked), no count, counted as the celtic_cross tool', () => {
    for (const lang of ['en', 'es'] as const) {
      const config = panelConfig('celtic_cross', lang);
      expect([config.tool, config.kind, config.topic, config.countToggle, config.yesNoCount, config.placeholderKey]).toEqual([
        'celtic_cross', 'celtic_cross', null, false, false, 'celticPlaceholder']);
      expect(t(lang)[drawLabelKey(config, 'celtic_cross')]).toBe(lang === 'en' ? 'Lay out the Celtic Cross' : 'Echar la cruz celta');
      expect(buildCreateBody(config, { kind: 'celtic_cross', question: ' Work? ', situation: null, tz: 'Europe/Madrid' }))
        .toEqual({ lang, kind: 'celtic_cross', question: 'Work?', tz: 'Europe/Madrid' });
    }
    expect(cardsFor('celtic_cross')).toBe(10);
    expect(toolFor(panelConfig('celtic_cross', 'en'), 'celtic_cross')).toBe('celtic_cross');
  });
});


describe('the Celtic Cross topic buttons (stage 8.3, owner decision 71)', () => {
  it('offers love, work, yourself and a decision with the site\'s topic names; only the cross has them', () => {
    expect(panelConfig('celtic_cross', 'en').topicChoice).toBe(true);
    for (const page of ['home', 'one_card', 'yes_no', 'love', 'three_cards'] as const) {
      expect(panelConfig(page, 'es').topicChoice).toBe(false);
    }
    expect(TOPIC_CHOICES.map((k) => t('en')[topicKey(k)])).toEqual(['Love', 'Work', 'Yourself', 'A decision']);
    expect(TOPIC_CHOICES.map((k) => t('es')[topicKey(k)])).toEqual(['Amor', 'Trabajo', 'Sobre ti', 'Una decisión']);
  });

  it('sends the picked topic, and none when nothing is picked; the love tool keeps its own', () => {
    const cross = panelConfig('celtic_cross', 'en');
    const input = { kind: 'celtic_cross' as const, question: '', situation: null, tz: undefined };
    expect(buildCreateBody(cross, { ...input, topic: 'work' })).toEqual({ lang: 'en', kind: 'celtic_cross', topic: 'work' });
    expect(buildCreateBody(cross, { ...input, topic: null })).toEqual({ lang: 'en', kind: 'celtic_cross' });
    expect(buildCreateBody(cross, input)).toEqual({ lang: 'en', kind: 'celtic_cross' });
    expect(buildCreateBody(panelConfig('love', 'en'), { ...input, kind: 'three', topic: 'work' }).topic).toBe('love');
    expect(buildCreateBody(panelConfig('home', 'en'), { ...input, kind: 'three', topic: 'work' }).topic).toBeUndefined();
  });
});
