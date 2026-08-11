// Single source of truth for student-facing help content.
//
// Each topic is authored as a Markdown file under ./content and imported as a raw
// string (Vite `?raw`). Both surfaces read from here: the dedicated Help page
// (`HelpView`) renders the full set grouped into its left nav, and each interface's
// `?` button (`HelpButton` → `HelpModal`) renders a single topic by id.

import type { ExerciseKind } from '../lib/exerciseCounts';
import { KIND_INTROS, kindIntroBody } from './kindIntros';

import welcome from './content/welcome.md?raw';
import learningToolsOverview from './content/learning-tools-overview.md?raw';
import howMiraLearns from './content/how-mira-learns-about-you.md?raw';
import exerciseLibrary from './content/exercise-library.md?raw';
import taOfficeHours from './content/ta-office-hours.md?raw';
import pairCoding from './content/pair-coding.md?raw';
import brokenCode from './content/broken-code.md?raw';
import predictRun from './content/predict-run.md?raw';
import aiAssistedDevelopment from './content/ai-assisted-development.md?raw';
import mentorChat from './content/mentor-chat.md?raw';
import mySkills from './content/my-skills.md?raw';
import whatTheAiCanDo from './content/what-the-ai-can-do.md?raw';
import settingsAndData from './content/settings-and-data.md?raw';
import gettingTheMost from './content/getting-the-most-from-mira.md?raw';
import faq from './content/faq.md?raw';

export type HelpTopicId =
  | 'welcome'
  | 'learning-tools-overview'
  | 'how-mira-learns-about-you'
  | 'exercise-library'
  | 'ta-office-hours'
  | 'pair-coding'
  | 'broken-code'
  | 'predict-run'
  | 'ai-assisted-development'
  | 'mentor-chat'
  | 'my-skills'
  | 'what-the-ai-can-do'
  | 'settings-and-data'
  | 'getting-the-most-from-mira'
  | 'faq';

export type HelpGroup =
  | 'Getting Started'
  | 'Using Exercises'
  | 'The Learning Tools'
  | 'Reference';

export interface HelpTopic {
  id: HelpTopicId;
  /** Short label shown in the nav and as the modal title. */
  title: string;
  group: HelpGroup;
  /** Markdown body. */
  body: string;
}

/**
 * Body for an exercise kind's help page: the same Intro text its in-session `?`
 * window opens with, followed by the long-form detail that would not fit in a
 * modal. Composing it here is what stops the two surfaces drifting — there is
 * one copy of the introduction, and the long-form file starts at its first
 * `##` section rather than restating it.
 */
function kindPage(kind: ExerciseKind, longForm: string): string {
  const intro = KIND_INTROS[kind];
  return `# ${intro.title}\n\n${kindIntroBody(kind).trim()}\n\n${longForm}`;
}

// Ordered: nav groups render in first-appearance order, topics in array order.
export const HELP_TOPICS: HelpTopic[] = [
  { id: 'welcome', title: 'Welcome to MIRA', group: 'Getting Started', body: welcome },
  { id: 'learning-tools-overview', title: 'The learning tools', group: 'Getting Started', body: learningToolsOverview },
  { id: 'how-mira-learns-about-you', title: 'How MIRA learns about you', group: 'Getting Started', body: howMiraLearns },

  { id: 'exercise-library', title: 'Managing exercises', group: 'Using Exercises', body: exerciseLibrary },

  { id: 'ta-office-hours', title: 'TA Office Hours', group: 'The Learning Tools', body: kindPage('ta_office_hours', taOfficeHours) },
  { id: 'pair-coding', title: 'Pair Coding', group: 'The Learning Tools', body: kindPage('pair_coding', pairCoding) },
  { id: 'broken-code', title: 'Broken Code', group: 'The Learning Tools', body: kindPage('broken_code', brokenCode) },
  { id: 'predict-run', title: 'Predict & Run', group: 'The Learning Tools', body: kindPage('predict_run', predictRun) },
  { id: 'ai-assisted-development', title: 'AI-Assisted Development', group: 'The Learning Tools', body: kindPage('ai_assisted_dev', aiAssistedDevelopment) },
  { id: 'mentor-chat', title: 'Mentor Chat', group: 'The Learning Tools', body: mentorChat },
  { id: 'my-skills', title: 'My Skills', group: 'The Learning Tools', body: mySkills },

  { id: 'what-the-ai-can-do', title: 'What the AI can do', group: 'Reference', body: whatTheAiCanDo },
  { id: 'settings-and-data', title: 'Settings & your data', group: 'Reference', body: settingsAndData },
  { id: 'getting-the-most-from-mira', title: 'Getting the most from MIRA', group: 'Reference', body: gettingTheMost },
  { id: 'faq', title: 'FAQ', group: 'Reference', body: faq },
];

/** Topic ids that interface `?` buttons deep-link to. Keep in sync with the wiring in views. */
export const WIRED_HELP_TOPICS: HelpTopicId[] = [
  'exercise-library',
  'ta-office-hours',
  'pair-coding',
  'broken-code',
  'predict-run',
  'ai-assisted-development',
  'mentor-chat',
  'my-skills',
  'settings-and-data',
];

export function getHelpTopic(id: HelpTopicId): HelpTopic | undefined {
  return HELP_TOPICS.find((t) => t.id === id);
}

/** Group order derived from first appearance in HELP_TOPICS. */
export function helpGroups(): { group: HelpGroup; topics: HelpTopic[] }[] {
  const groups: { group: HelpGroup; topics: HelpTopic[] }[] = [];
  for (const topic of HELP_TOPICS) {
    let entry = groups.find((g) => g.group === topic.group);
    if (!entry) {
      entry = { group: topic.group, topics: [] };
      groups.push(entry);
    }
    entry.topics.push(topic);
  }
  return groups;
}
