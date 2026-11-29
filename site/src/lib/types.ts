// Shapes shared by the site's modules: page language, tools, and what the API (api/README.md) sends back.

export type Lang = 'en' | 'es';
export const LANGS: readonly Lang[] = ['en', 'es'];

/** The `tool` of docs/design/analytics-events.md that the pages use (three_cards: /es/tiradas/3-cartas, stage 6;
 * celtic_cross: /spreads/celtic-cross and /es/tiradas/cruz-celta, stage 8.3). */
export type Tool = 'home' | 'one_card' | 'yes_no' | 'love' | 'daily' | 'three_cards' | 'celtic_cross';

/** A topic a person may pick (stage 8.3, owner decision 71: the Celtic Cross; the love tool sends love). The API also
 * knows `general`, which no page sends. */
export type Topic = 'love' | 'work' | 'self' | 'decision';

/** `kind` of POST /api/readings. */
export type Kind = 'one' | 'three' | 'yes_no' | 'card_page' | 'celtic_cross';

/** Past, present, path (three cards); card (one card, yes/no); the Celtic Cross's ten places (stage 8.3 §3), its first
 * being "present". */
export type Position = 'past' | 'present' | 'path' | 'card' | 'challenge' | 'crown' | 'foundation' | 'recent_past'
  | 'near_future' | 'self' | 'environment' | 'hopes_fears' | 'outcome';

/** A yes/no answer: the reading's verdict, or one card's own vote (spec 4.5 §4). */
export type Vote = 'yes' | 'no' | 'unclear';

/** How many cards a yes/no reading draws (spec 4.5 §4); one is the default. */
export type CardCount = 1 | 3;

export type Situation = 'single' | 'relationship' | 'after_breakup' | 'complicated';
export const SITUATIONS: readonly Situation[] = ['single', 'relationship', 'after_breakup', 'complicated'];

export interface DrawnCard {
  card_id: string;
  position: Position;
  reversed: boolean;
  name: string;
  vote?: Vote; // a yes/no reading with a verdict: this card's own vote (spec 4.5 §4)
}

export interface Verdict {
  value: Vote;
  label: string;
}

/** Stage 8.2 §2: one of the owner's earlier readings on the same topic, for "Earlier on this topic". */
export interface EarlierReading {
  id: string;
  created_at: string;
  kind: Kind;
  cards: DrawnCard[];
  outcome: 'yes' | 'partly' | 'no' | null;
}

/** 201 of POST /api/readings. */
export interface ReadingCreated {
  id: string;
  lang: Lang;
  kind: Kind;
  cards: DrawnCard[];
  verdict: Verdict | null;
  soft_line: string | null;
  remaining: number;
  /** Stage 8.2 §2: up to 3, newest first; [] for a guest or a reading without a topic (absent from an older API). */
  earlier?: EarlierReading[];
  /** The topic the reading was made with (the owner's view of POST /api/readings). */
  topic?: Topic | null;
}

export interface HelpLine {
  name: string;
  number?: string;
  sms?: string;
  url?: string;
  note?: string;
  channels: string[];
  hours: string | null;
  topic: string;
  purpose: string;
}

/** 200 {"group": "crisis", ...} of POST /api/readings and of a follow-up, and the `crisis` stream event. */
export interface CrisisPayload {
  group: 'crisis';
  crisis: {
    title: string;
    body: string;
    not_saved: string;
    contacts_intro: string;
    emergency_line: string;
    fallback_contacts: string;
    closing: string;
  };
  helplines: { country: string | null; source: string; lines: HelpLine[] };
}

export interface FollowupCounts {
  followups_left: number;
  followup_attempts_left: number;
}

/** GET /api/readings/{id} for its owner (the fields 4.4a uses). */
export interface ReadingView extends FollowupCounts {
  id: string;
  kind: Kind;
  cards: DrawnCard[];
  verdict: Verdict | null;
  soft_line: string | null;
  answer: Record<string, string> | null;
  answer_shown: 'model' | 'fallback' | 'crisis' | null;
  status: 'pending' | 'streaming' | 'done';
  retries_left: number;
  followups: SavedFollowup[];
}

/** A follow-up with its answer as GET /api/readings/{id} keeps it (answered ones only). */
export interface SavedFollowup {
  n: number;
  question: string;
  answer: string | null;
  soft_line: string | null;
}

/** The evening mark under the Card of the Day (stage 8.1 §2.3). */
export type Felt = 'yes' | 'partly' | 'no';
export const FELTS: readonly Felt[] = ['yes', 'partly', 'no'];

export interface DailyMark {
  felt: Felt | null;
  note: string | null;
}

/** 200 of GET /api/daily. Stage 8.1: the streak, and today's mark for an account (null for a guest). */
export interface DailyCard {
  day: string;
  card: { card_id: string; name: string; reversed: boolean };
  text: string;
  source: 'cache' | 'fallback';
  streak?: number;
  best_streak?: number;
  mark?: DailyMark | null;
}

/** Body of POST /api/readings. */
export interface CreateBody {
  lang: Lang;
  kind: Kind;
  question?: string;
  topic?: Topic;
  situation?: Situation;
  card_id?: string;
  tz?: string;
  turnstile_token?: string;
  count?: CardCount; // yes/no only
  request_id?: string; // spec 4.5 §5: one number per press of Draw, the same on its one automatic repeat
}
