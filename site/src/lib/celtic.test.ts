import { describe, expect, it } from 'vitest';
import { POSITION_KEYS, cardLabel, isCeltic, paragraphId, positionName } from './celtic';
import type { DrawnCard } from './types';

const TOWER: DrawnCard = { card_id: 'major-16-tower', name: 'The Tower', position: 'challenge', reversed: true };

describe('the Celtic Cross on the site (stage 8.3 §3)', () => {
  it('names the ten places in Waite\'s order in both languages', () => {
    const places = ['present', 'challenge', 'crown', 'foundation', 'recent_past', 'near_future', 'self', 'environment',
      'hopes_fears', 'outcome'] as const;
    expect(places.map((p) => positionName(p, 'en'))).toEqual(['Present', 'Challenge', 'Crown', 'Foundation',
      'Recent past', 'Near future', 'You', 'Environment', 'Hopes and fears', 'Outcome']);
    expect(places.map((p) => positionName(p, 'es'))).toEqual(['Presente', 'Desafío', 'Corona', 'Base',
      'Pasado reciente', 'Futuro cercano', 'Tú', 'Entorno', 'Esperanzas y temores', 'Resultado']);
    expect(positionName('card', 'en')).toBeNull();
    expect(Object.keys(POSITION_KEYS)).toHaveLength(13);
  });

  it('labels a paragraph with its number and place; the other spreads keep theirs', () => {
    expect(cardLabel(TOWER, 'en', 2)).toBe('2. Challenge · The Tower, reversed');
    expect(cardLabel({ ...TOWER, name: 'La Torre' }, 'es', 2)).toBe('2. Desafío · La Torre, al revés');
    expect(cardLabel({ ...TOWER, position: 'past', reversed: false }, 'en')).toBe('Past · The Tower');
    expect(cardLabel({ ...TOWER, position: 'card', reversed: false }, 'en')).toBe('The Tower');
  });

  it('knows a Celtic Cross by its ten cards and gives each paragraph an id', () => {
    expect(isCeltic(Array(10).fill(TOWER))).toBe(true);
    expect(isCeltic(Array(3).fill(TOWER))).toBe(false);
    expect(paragraphId(7)).toBe('celtic-card-7');
  });
});
