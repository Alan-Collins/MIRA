// Per-exercise-kind orientation: the four short tabs a student meets the first
// time they open an exercise of a given kind, and can reopen any time from the
// `?` button (`KindIntroButton` → `KindIntroModal`).
//
// Relationship to `registry.ts`: this is the *short* surface, read mid-session.
// The help page is the long one, read deliberately. They cannot drift apart at
// the top, because each kind's help topic is composed from the Intro tab file
// here plus its long-form Markdown (see `registry.ts`).
//
// Bodies are authored as Markdown under ./content/kinds/<kind>/ and imported raw
// (Vite `?raw`), matching how `registry.ts` loads help topics.

import type { ExerciseKind } from '../lib/exerciseCounts';
import type { HelpTopicId } from './registry';

import officeHoursIntro from './content/kinds/ta_office_hours/intro.md?raw';
import officeHoursWhy from './content/kinds/ta_office_hours/why.md?raw';
import officeHoursHow from './content/kinds/ta_office_hours/how.md?raw';
import officeHoursAround from './content/kinds/ta_office_hours/around.md?raw';

import pairIntro from './content/kinds/pair_coding/intro.md?raw';
import pairWhy from './content/kinds/pair_coding/why.md?raw';
import pairHow from './content/kinds/pair_coding/how.md?raw';
import pairAround from './content/kinds/pair_coding/around.md?raw';

import brokenIntro from './content/kinds/broken_code/intro.md?raw';
import brokenWhy from './content/kinds/broken_code/why.md?raw';
import brokenHow from './content/kinds/broken_code/how.md?raw';
import brokenAround from './content/kinds/broken_code/around.md?raw';

import predictIntro from './content/kinds/predict_run/intro.md?raw';
import predictWhy from './content/kinds/predict_run/why.md?raw';
import predictHow from './content/kinds/predict_run/how.md?raw';
import predictAround from './content/kinds/predict_run/around.md?raw';

import aidevIntro from './content/kinds/ai_assisted_dev/intro.md?raw';
import aidevWhy from './content/kinds/ai_assisted_dev/why.md?raw';
import aidevHow from './content/kinds/ai_assisted_dev/how.md?raw';
import aidevAround from './content/kinds/ai_assisted_dev/around.md?raw';

export type KindIntroTabId = 'intro' | 'why' | 'how' | 'around';

/** Tab order. Intro first because it is what a first-time student needs. */
export const KIND_INTRO_TAB_IDS: readonly KindIntroTabId[] = ['intro', 'why', 'how', 'around'];

export const KIND_INTRO_TAB_LABELS: Record<KindIntroTabId, string> = {
  intro: 'Intro',
  why: 'Why it helps',
  how: 'How to do well',
  around: 'Getting around',
};

export interface KindIntroTab {
  id: KindIntroTabId;
  label: string;
  /** Markdown body. */
  body: string;
}

export interface KindIntro {
  kind: ExerciseKind;
  /** Display name of the exercise kind, e.g. "Pair Coding". */
  title: string;
  /** The full help page this kind's "Open full help" button goes to. */
  helpTopicId: HelpTopicId;
  tabs: KindIntroTab[];
}

function tabs(bodies: Record<KindIntroTabId, string>): KindIntroTab[] {
  return KIND_INTRO_TAB_IDS.map((id) => ({
    id,
    label: KIND_INTRO_TAB_LABELS[id],
    body: bodies[id],
  }));
}

export const KIND_INTROS: Record<ExerciseKind, KindIntro> = {
  ta_office_hours: {
    kind: 'ta_office_hours',
    title: 'TA Office Hours',
    helpTopicId: 'ta-office-hours',
    tabs: tabs({
      intro: officeHoursIntro,
      why: officeHoursWhy,
      how: officeHoursHow,
      around: officeHoursAround,
    }),
  },
  pair_coding: {
    kind: 'pair_coding',
    title: 'Pair Coding',
    helpTopicId: 'pair-coding',
    tabs: tabs({ intro: pairIntro, why: pairWhy, how: pairHow, around: pairAround }),
  },
  broken_code: {
    kind: 'broken_code',
    title: 'Broken Code',
    helpTopicId: 'broken-code',
    tabs: tabs({ intro: brokenIntro, why: brokenWhy, how: brokenHow, around: brokenAround }),
  },
  predict_run: {
    kind: 'predict_run',
    title: 'Predict & Run',
    helpTopicId: 'predict-run',
    tabs: tabs({
      intro: predictIntro,
      why: predictWhy,
      how: predictHow,
      around: predictAround,
    }),
  },
  ai_assisted_dev: {
    kind: 'ai_assisted_dev',
    title: 'AI-Assisted Development',
    helpTopicId: 'ai-assisted-development',
    tabs: tabs({ intro: aidevIntro, why: aidevWhy, how: aidevHow, around: aidevAround }),
  },
};

export function getKindIntro(kind: ExerciseKind): KindIntro | undefined {
  return KIND_INTROS[kind];
}

/** The Intro tab's Markdown — also the opening of the kind's help page. */
export function kindIntroBody(kind: ExerciseKind): string {
  const tab = KIND_INTROS[kind]?.tabs.find((t) => t.id === 'intro');
  return tab ? tab.body : '';
}
