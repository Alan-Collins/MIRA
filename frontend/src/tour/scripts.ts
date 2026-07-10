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
// never a mismatch. The student writes a correct *basic* comparison loop but never handles `N`,
// seeding the misconception the mentor chat later resolves. The driver AI never writes code — it
// surfaces the gap Socratically with a behavioural question, never "your tests failed".

/** The Python starter the student is handed (also the editor's initial value). */
export const PAIR_STARTER_CODE = `def count_mismatches(seq_a, seq_b):
    """Count the positions where two equal-length DNA sequences differ.

    N marks an unknown base and should never count as a mismatch.
    """
    # TODO: implement
    pass
`;

/** The student's basic comparison loop — correct on plain bases, silent on N. */
const PAIR_BASIC_LOOP = `def count_mismatches(seq_a, seq_b):
    """Count the positions where two equal-length DNA sequences differ.

    N marks an unknown base and should never count as a mismatch.
    """
    count = 0
    for a, b in zip(seq_a, seq_b):
        if a != b:
            count += 1
    return count


print("Mismatches:", count_mismatches("ACGTACGT", "ACGAACGA"))
`;

/**
 * The exact in-chat tool-use notice for `run_hidden_tests`, verbatim from the backend's
 * `TOOL_NOTICES` map plus the `notify_tool_use` "using <tool> to <description>" framing
 * (`backend/src/mira/orchestration/handlers/base.py`). Kept as a constant so the test can assert
 * byte-for-byte fidelity — the demo must not paraphrase a shipped system message.
 */
export const RUN_HIDDEN_TESTS_NOTICE =
  "using run_hidden_tests to privately check your current code against the exercise's hidden tests";

export const PAIR_CODING_SCRIPT: ScriptEvent[] = [
  // Beat 1 — the student types out a correct basic comparison loop, then sends a [CODE CHANGE].
  { kind: 'set-code', code: PAIR_BASIC_LOOP },
  {
    kind: 'user-message',
    text: 'I looped over both sequences with zip and counted every position where the bases differ.',
  },
  { kind: 'pause', ms: 2600 },

  // Beat 2 — Run executes the student's own script (no test harness); a simple no-N case passes.
  {
    kind: 'terminal',
    lines: [
      { stream: 'stdout', text: 'Mismatches: 2' },
    ],
  },
  { kind: 'pause', ms: 2600 },

  // Beat 3 — the AI turn fires run_hidden_tests (visible pill), then streams a *behavioural*
  // leading question. It never reveals hidden-test output or says "tests failed".
  { kind: 'system', text: RUN_HIDDEN_TESTS_NOTICE },
  {
    kind: 'peer-stream',
    sender: 'Pair Coder',
    text:
      "Nice — that handles the ordinary bases cleanly. I ran your function on a pair of sequences " +
      'where one had an N in it and got a result I did not expect. What do you think should happen ' +
      'at a position where one of the bases is N, an unknown base?',
  },
  { kind: 'pause', ms: 2800 },

  // Beat 4 — a tentative, incomplete answer (partial insight, no fix). The student then leaves via
  // the highlighted Leave button; the session ends in progress with N-handling unresolved.
  {
    kind: 'user-message',
    text:
      "Hmm. I guess if a base is N we don't actually know it, so maybe it shouldn't count as a " +
      "difference? I'm not sure how I'd change the loop to skip those yet.",
  },
];

// ── Mentor chat (mentor_standalone) ─────────────────────────────────────────────────────────────
//
// The mentor picks up the ambiguous-base (`N`) gap the pair-coding exercise left open, diagnoses
// the misconception Socratically, and creates a targeted practice exercise — closing the loop. Its
// tools are real, so each fires a verbatim `TOOL_NOTICES` system pill (design §4/§5). The
// create_exercise beat posts a clickable `#/exercise/<id>` link, kept inert/decorative in the tour.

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

export const MENTOR_SCRIPT: ScriptEvent[] = [
  // Greeting — the mentor opens by offering to look back over recent work.
  {
    kind: 'peer-stream',
    sender: 'Mentor',
    text:
      "Hi again! I'm your mentor — I can look back over your recent sessions and help you dig into " +
      'anything that still feels fuzzy. What would you like to go over?',
  },
  { kind: 'pause', ms: 2600 },

  // The student asks to review the exercise they just left in progress.
  {
    kind: 'user-message',
    text:
      'Can we review the DNA exercise I just did? I got the basic comparison working but ran out of ' +
      'time on part of it.',
  },
  { kind: 'pause', ms: 2600 },

  // The mentor really looks it up — a visible list_student_exercises pill — then gives a grounded
  // reply that names the N-handling gap and asks a Socratic diagnostic question.
  { kind: 'system', text: LIST_STUDENT_EXERCISES_NOTICE },
  {
    kind: 'peer-stream',
    sender: 'Mentor',
    text:
      'I pulled up that session. Your mismatch-counting loop looked solid — you iterated over both ' +
      'sequences and counted every differing position correctly. The one piece you left open was ' +
      'the unknown base, N. When one of the two bases at a position is N, what does your current ' +
      'loop count it as?',
  },
  { kind: 'pause', ms: 2800 },

  // The student reveals the ambiguous-base misconception (N treated as just another mismatch).
  {
    kind: 'user-message',
    text:
      "It still counts as a mismatch, I think — N isn't equal to the other base, so my condition " +
      'flags it. I sort of assumed that was fine; an N is different from an A, right?',
  },
  { kind: 'pause', ms: 2600 },

  // The mentor names the misconception, sketches the fix (never writing the code for them), and
  // offers a targeted practice exercise.
  {
    kind: 'peer-stream',
    sender: 'Mentor',
    text:
      "That's the crux of it. N doesn't mean 'a base that differs' — it means 'we don't know this " +
      "base yet.' So at an N position we can't claim the sequences differ, and it shouldn't add to " +
      'the mismatch count. The fix is a single guard: skip the comparison whenever either base is ' +
      'N. Want me to build you a short exercise to practice exactly that?',
  },
  { kind: 'pause', ms: 2600 },

  { kind: 'user-message', text: 'Yes please, that would really help.' },
  { kind: 'pause', ms: 2600 },

  // The mentor really builds it — a visible create_exercise pill — then posts the clickable
  // practice link into chat, closing the loop the exercise opened.
  { kind: 'system', text: CREATE_EXERCISE_NOTICE },
  {
    kind: 'peer-stream',
    sender: 'Mentor',
    text:
      'Done — here is a focused exercise that drops you straight into the ambiguous-base case: ' +
      `[Practice: handling unknown bases](#/exercise/${MENTOR_PRACTICE_EXERCISE_ID}). Work through ` +
      'it whenever you are ready, and ping me if you get stuck.',
  },
];
