import type { ScriptEvent } from './useTourScript';
import gptAnswer from './whyMiraGptAnswer.md?raw';

/**
 * The scripted "generic chatbot" exchange played by `TourChatbotView` in the
 * Why-use-MIRA prologue. The student asks for help with the same DNA-mismatch
 * task the main tour's pair-coding exercise practices; the chatbot hands back a
 * complete, well-explained solution.
 */
export const WHY_MIRA_USER_PROMPT =
  'My professor set me the task of writing a Python function to count the mismatches between ' +
  'two equal-length DNA sequences, handling unknown bases. Work through it with me.';

export const WHY_MIRA_ASSISTANT_NAME = 'Assistant';

/** The chatbot's full wall-of-text answer (authored as markdown, imported raw). */
export const WHY_MIRA_GPT_ANSWER: string = gptAnswer;

/**
 * Deliberately NOT wrapped in `withHumanPacing`: after a short "thinking" beat
 * the complete answer lands in a single `peer-message` tick. The instant
 * completeness — nothing left for the student to do — is the demonstration.
 */
export const WHY_MIRA_SCRIPT: ScriptEvent[] = [
  { kind: 'user-message', text: WHY_MIRA_USER_PROMPT },
  { kind: 'pause', ms: 1500 },
  { kind: 'peer-message', sender: WHY_MIRA_ASSISTANT_NAME, text: WHY_MIRA_GPT_ANSWER },
  // No trailing hold: the scene simply stops on the landed answer and waits for
  // the visitor's Proceed click, so nothing covers it while they read.
];
