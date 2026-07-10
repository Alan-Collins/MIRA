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
