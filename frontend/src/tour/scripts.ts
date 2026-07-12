import type { ScriptEvent } from './useTourScript';

/**
 * Canned conversation timelines for the two animated tour session views. Each is a plain
 * {@link ScriptEvent}[] replayed by `useTourScript`; the views supply the state sinks. See
 * `.scratch/guided_tour/design.md` §4 (the beats) and §5 (fidelity rules) — these scripts mirror
 * production exactly and must not leak anything the real personas wouldn't say.
 */

// ── Pair-coding exercise (pair_coder, driver mode) ──────────────────────────────────────────────
//
// Task: count mismatches between two equal-length DNA sequences, treating `N` (an unknown base) as
// never a mismatch. The AI partner opens by restating the task, the student proposes an approach,
// and only then writes a *basic* comparison loop that mishandles `N`. The partner surfaces the gap
// Socratically (never "your tests failed"), and the student — with that nudge — adds the guard and
// *completes* the exercise. Because the fix came with help, the assessment later caps that skill at
// "shown with help", which the mentor chat then helps the student lock in on their own.

/** The Python starter the student is handed (also the editor's initial value). */
export const PAIR_STARTER_CODE = `def count_mismatches(seq_a, seq_b):
    """Count the positions where two equal-length DNA sequences differ."""
    # TODO: implement
    pass
`;

/** The student's first attempt — correct on plain bases, but silent on N. */
const PAIR_BASIC_LOOP = `def count_mismatches(seq_a, seq_b):
    """Count the positions where two equal-length DNA sequences differ."""
    count = 0
    for a, b in zip(seq_a, seq_b):
        if a != b:
            count += 1
    return count


print("Mismatches:", count_mismatches("ACGTACGT", "ACGAACGA"))
`;

/** The student's finished version — a single guard skips any position with an unknown base. */
const PAIR_FIXED_LOOP = `def count_mismatches(seq_a, seq_b):
    """Count the positions where two equal-length DNA sequences differ."""
    count = 0
    for a, b in zip(seq_a, seq_b):
        if a == "N" or b == "N":
            continue
        if a != b:
            count += 1
    return count


print("Mismatches:", count_mismatches("ACGTACGT", "ACGNACGA"))
`;

/**
 * The exact in-chat tool-use notice for `run_hidden_tests`, verbatim from the backend's
 * `TOOL_NOTICES` map plus the `notify_tool_use` "using <tool> to <description>" framing
 * (`backend/src/mira/orchestration/handlers/base.py`). Kept as a constant so the test can assert
 * byte-for-byte fidelity — the demo must not paraphrase a shipped system message.
 */
export const RUN_HIDDEN_TESTS_NOTICE =
  "using run_hidden_tests to privately check your current code against the exercise's hidden tests";

// ── Conversation pacing ─────────────────────────────────────────────────────────────────────────
//
// A human turn is: *read* the partner's last message, then *type* a reply — so the beat before a
// student message scales with both lengths, which reads far more naturally than a flat interval
// (a one-word "Yes please" shouldn't sit as long as a three-sentence rebuttal). The AI streams its
// replies, so it needs only a short fixed "thinking" beat before the tokens start; running code and
// sharing a snippet you just typed get their own hand-tuned beats. Keeping this a post-process over
// a bare content timeline leaves the scripts below readable as pure content and the shared
// `useTourScript` player untouched.
const REACT_MS = 1400; // baseline reaction before a human acts
const READ_MS_PER_CHAR = 15; // skim-reading the partner's previous message
const TYPE_MS_PER_CHAR = 20; // typing your own reply
const THINK_MS = 1800; // beat before the AI begins streaming a reply
const TOOL_AFTER_USER_MS = 2000; // beat after a user turn before the AI's tool-use pill appears
const RUN_MS = 2200; // hitting Run and waiting for the program to execute
const SHARE_MS = 1500; // sharing code you just finished typing ("here's my version")
const MIN_BEAT_MS = 5000; // a student turn never feels quicker than this…
const MAX_BEAT_MS = 10000; // …nor drags longer, however long the messages are

const clampBeat = (ms: number) => Math.min(MAX_BEAT_MS, Math.max(MIN_BEAT_MS, ms));

function withHumanPacing(events: ScriptEvent[]): ScriptEvent[] {
  const out: ScriptEvent[] = [];
  let lastPeerText = '';
  let prevKind: ScriptEvent['kind'] | null = null;
  for (const ev of events) {
    if (ev.kind === 'user-message') {
      // Just typed code or ran it → a quick "here's my version / here's the result"; otherwise
      // read the partner's message + type your reply.
      out.push({
        kind: 'pause',
        ms:
          prevKind === 'set-code' || prevKind === 'terminal'
            ? SHARE_MS
            : clampBeat(REACT_MS + READ_MS_PER_CHAR * lastPeerText.length + TYPE_MS_PER_CHAR * ev.text.length),
      });
    } else if (ev.kind === 'peer-stream') {
      out.push({ kind: 'pause', ms: THINK_MS });
    } else if (ev.kind === 'set-code') {
      // Read the partner's "go ahead and write it" prompt; the typing is the code animation itself.
      out.push({ kind: 'pause', ms: REACT_MS + READ_MS_PER_CHAR * lastPeerText.length });
    } else if (ev.kind === 'terminal') {
      out.push({ kind: 'pause', ms: RUN_MS });
    } else if (ev.kind === 'system' && prevKind === 'user-message') {
      // The AI "reads" the student's message before reaching for a tool — a beat so
      // the tool-use pill doesn't snap in the instant the user finishes typing.
      out.push({ kind: 'pause', ms: TOOL_AFTER_USER_MS });
    }
    out.push(ev);
    if (ev.kind === 'peer-stream') lastPeerText = ev.text;
    if (ev.kind !== 'pause') prevKind = ev.kind;
  }
  return out;
}

/** Terminal prompt echoed before a run, so the output panel reads like a real shell session
 *  (`$ python submission.py`). The `stdin` stream renders with the `$ ` prompt (see TerminalLine). */
const RUN_PROMPT = { stream: 'stdin', text: 'python submission.py' } as const;

export const PAIR_CODING_SCRIPT: ScriptEvent[] = withHumanPacing([
  // Beat 1 — the partner opens by restating the task (as the real pair_coder does on session start).
  {
    kind: 'peer-stream',
    sender: 'Pair Coder',
    text:
      "Hi! Let's work through this one together. The goal is to count the mismatches between two " +
      "equal-length DNA sequences, handling unknown bases. How do you want to start?",
  },

  // Beat 2 — the student proposes an approach before writing anything.
  {
    kind: 'user-message',
    text: "I'll loop over both sequences together with zip and count every position where the two bases differ.",
  },

  // Beat 3 — the partner agrees; only now does the student write the code.
  {
    kind: 'peer-stream',
    sender: 'Pair Coder',
    text: 'Sounds like a solid plan — zip lines the sequences up position by position. Go ahead and write it.',
  },

  // Beat 4 — the basic loop is typed into the editor; the student runs it themselves (the terminal
  // is populated by their own Run, not by any tool call), then sends the result to the partner.
  { kind: 'set-code', code: PAIR_BASIC_LOOP },
  { kind: 'terminal', lines: [RUN_PROMPT, { stream: 'stdout', text: 'Mismatches: 2' }] },
  { kind: 'user-message', text: "Here's my first version." },

  // Beat 6 — the partner fires run_hidden_tests (visible pill), then streams a *behavioural* leading
  // question. It never reveals hidden-test output or says "tests failed".
  { kind: 'system', text: RUN_HIDDEN_TESTS_NOTICE },
  {
    kind: 'peer-stream',
    sender: 'Pair Coder',
    text:
      "Nice — that handles the ordinary bases cleanly. However, you code fails a test where one sequence contains 'N'. " +
      "What do you think an 'N' in a DNA sequence means and how should you handle it in your code?",
  },

  // Beat 7 — with the nudge, the student reasons to the fix.
  {
    kind: 'user-message',
    text:
      "I'm not sure what 'N' means. Is it another base like A, T, C, and G?",
  },
  // Beat 8 — the partner corrects the misconception.
  {
    kind: 'peer-stream',
    sender: 'Pair Coder',
    text: "No, 'N' isn't another base. It's a character used to indicate that the base at that " +
    "position is unknown. An 'N' in a sequence means we don't know if the base is A, T, C, or G. " +
    "How do you think we can handle that in your code?",
  },
  // Beat 9 — with the nudge, the student reasons to the fix.
  {
    kind: 'user-message',
    text:
      "Oh, Ok. So if an 'N' means we don't know what the base is then we shouldn't count it as a difference " +
      "because the base might be the same. I guess we could skip those bases in the loop.",
  },
  // Beat 10 — the partner encourages; the student writes the finished version.
  {
    kind: 'peer-stream',
    sender: 'Pair Coder',
    text: "That's the right instinct — give it a go.",
  },
  // The student writes the finished version, runs it themselves (the run now ignores the N
  // position), then shares the result — the partner re-checks and confirms it's complete.
  { kind: 'set-code', code: PAIR_FIXED_LOOP },
  { kind: 'terminal', lines: [RUN_PROMPT, { stream: 'stdout', text: 'Mismatches: 1' }] },
  {
    kind: 'user-message',
    text: 'Added a check that skips a position whenever either base is N, then runs the comparison on the rest.',
  },
  { kind: 'system', text: RUN_HIDDEN_TESTS_NOTICE },
  {
    kind: 'peer-stream',
    sender: 'Pair Coder',
    text:
      "That's it — with that guard, the N position is skipped and every hidden test passes. Nice work; " +
      "you've finished the exercise.",
  },

  // Beat 12 — hold on the completed session for a few seconds before the tour prompts the exit.
  { kind: 'pause', ms: 5000 },
]);

// ── Mentor chat (mentor_standalone) ─────────────────────────────────────────────────────────────
//
// The student finished the pair-coding exercise but only handled the unknown base (`N`) with the
// partner's help, so the skill is "shown with help". Here the student asks the *conceptual* why —
// why N isn't a different base — and the mentor grounds an explanation in the real session (a
// verbatim `list_student_exercises` pill), then builds a short solo exercise so the student can
// lock the skill in on their own (a verbatim `create_exercise` pill + clickable, inert link).

/**
 * Verbatim `list_student_exercises` tool-use notice — the `TOOL_NOTICES` description plus the
 * `notify_tool_use` "using <tool> to <description>" framing (`base.py`). Kept as a constant so the
 * test can assert byte-for-byte fidelity with the shipped system message.
 */
export const LIST_STUDENT_EXERCISES_NOTICE =
  'using list_student_exercises to look up your exercise history';

/** Verbatim `create_exercise` tool-use notice (same framing as above). */
export const CREATE_EXERCISE_NOTICE =
  'using create_exercise to build a custom practice exercise for you';

/** Exercise id the mentor "creates"; matches the targeted-practice record in the canned profile
 *  (`demoData.ts` TOUR_OBJECTIVES → ambiguous-bases → exercise_id 501). */
export const MENTOR_PRACTICE_EXERCISE_ID = 501;

export const MENTOR_SCRIPT: ScriptEvent[] = withHumanPacing([
  // Greeting — the mentor opens by offering to look back over recent work.
  {
    kind: 'peer-stream',
    sender: 'Mentor',
    text:
      "Hi again! I'm your mentor — I can look back over your recent sessions and help you dig into " +
      'anything that still feels fuzzy. What would you like to go over?',
  },

  // The student asks the conceptual "why", having completed the exercise (with a nudge).
  {
    kind: 'user-message',
    text:
      'I just completed an exercise comparing bases and had to ignore differences when they are N. ' +
      'Can you talk me through why N is not a different base from other bases?',
  },

  // The mentor really looks it up — a visible list_student_exercises pill — then explains the
  // concept, grounded in the session the student just finished.
  { kind: 'system', text: LIST_STUDENT_EXERCISES_NOTICE },
  {
    kind: 'peer-stream',
    sender: 'Mentor',
    text:
      "I pulled up that session — nice work finishing it. Here's the idea. A, C, G and T are the " +
      "bases we've actually read. N isn't a fifth base — it's a placeholder meaning 'we couldn't " +
      "read this position.' So it isn't a *different* base; it's an *unknown* one. To call two " +
      "positions a mismatch you have to know both bases and see that they differ — and at an N you " +
      "simply don't know. Counting it as a difference would be claiming knowledge you don't have, " +
      'which is why you skip it.',
  },

  // The student consolidates the distinction in their own words.
  {
    kind: 'user-message',
    text: "That makes sense — 'unknown' isn't the same as 'different'. You can't compare against something you never read.",
  },

  // The mentor confirms and, since the fix came with help, offers a short solo exercise to lock it in.
  {
    kind: 'peer-stream',
    sender: 'Mentor',
    text:
      "Exactly. One thing I noticed: in that session your partner had to nudge you toward the N case, " +
      "so it's marked as *shown with help*. Want a short exercise to work the same idea on your own? " +
      "Doing it unassisted is what locks the skill in.",
  },

  { kind: 'user-message', text: 'Yes please, that would really help.' },

  // The mentor really builds it — a visible create_exercise pill — then posts the clickable
  // practice link into chat, closing the loop the exercise opened.
  { kind: 'system', text: CREATE_EXERCISE_NOTICE },
  {
    kind: 'peer-stream',
    sender: 'Mentor',
    text:
      'Done — here is a short one that drops you straight into the unknown-base case, to do on your ' +
      `own this time: [Practice: ignoring unknown bases](#/exercise/${MENTOR_PRACTICE_EXERCISE_ID}). ` +
      'Work through it whenever you are ready, and ping me if you get stuck.',
  },
]);
