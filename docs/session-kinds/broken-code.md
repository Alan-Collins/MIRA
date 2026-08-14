# The broken-code exercise

**Audience:** course managers authoring this kind, and anyone maintaining its code paths.
Part of the [per-kind series](README.md); it covers what the exercise is for, how the
session works, and exactly what the summarizer pipeline takes out of it.

---

## 1. What it is

The student is given one complete program containing exactly one planted bug, and a debugging
coach who knows the answer. Before they may touch the code they must submit a three-part
written diagnosis:

1. **Intended behaviour** — what is this code supposed to do?
2. **The bug** — what specifically is wrong?
3. **Proposed fix** — how would they change it?

The editor and the Run button stay **locked** until the coach judges that diagnosis sound and
calls `unlock_editor`. Only then can they edit, run, and verify.

The lock is the exercise. Everything else — the coach, the hidden tests, the fix — is
scaffolding around the fact that the student has to understand the program before they are
allowed to change it.

## 2. What it is for

Code is an expression of intent, and a fix is only a fix if it stays true to that intent. A
change that makes the error message go away while leaving the intended behaviour unmet is not
a repair; it is a suppression, and it is exactly what a student produces when they start from
the traceback.

The lock exists to make that impossible. Given a Run button, the natural move is to run the
code, read the error, and change the line named in it — but the line that throws is frequently
not the line that is wrong. Denying the run forces the student to reconstruct the author's
intent by reading, form a hypothesis about where reality diverges from it, and commit to that
hypothesis in writing before any evidence arrives.

Writing it down is what makes the session gradeable. A diagnosis held in someone's head can
be revised silently as the truth emerges; a submitted one cannot. The `[DIAGNOSIS]` message is
the student's own structured claim about intent, fault and fix, and the extractor treats it as
primary evidence.

### The form is a gate, not a channel

Separating the three questions is the point of the exercise, so a diagnosis typed into ordinary
chat has **not** been submitted, however correct it is. The coach is instructed to redirect the
student to the form **without evaluating what they said** — no confirming any part of it, no
unlocking. Confirming a chat-message diagnosis first would turn the form into a formality the
student fills in by copying the coach's answer back.

### Fit with learning objectives

`debugs / corrects` is purpose-built here, and this is the only kind that reliably reaches its
mastered floor — which requires **both** fixing the error and naming its cause. The diagnosis
supplies the naming; the unlocked editor supplies the fix.

The kind naturally elicits four more: `predicts / traces` (tracing execution to find the bug),
`identifies / locates` (singling out the faulty construct in a provided artifact),
`interprets` (reading the failing output once the editor opens), `explains / justifies` (why
the bug causes this symptom), and `states / defines` (question 1 is a definition).

It is poor for writing a solution from scratch, and — the trap worth naming — poor for **any
criterion unrelated to the single planted bug**. The bug must sit *on the concept* the
criterion covers. For an indexing criterion, plant an index or boundary error; a mutated
default argument in the same program exercises a different concept entirely and leaves the
targeted criterion *not observed*.

## 3. How a session runs

| Piece | Who authors it | Who sees it |
|---|---|---|
| Exercise description | manager | student only |
| Starter code (with the bug) | manager | student **and** coach |
| Manager prompt (the answer key) | manager | coach only |
| Hidden tests | manager | coach only (full source) |
| Sandbox file listing | derived at authoring time | both |
| The diagnosis | student | student and coach |
| The fix | student | both |

The **manager prompt is the answer key**: intended behaviour, the planted bug, the expected
fix, plus any "Manager guidance" section adding coaching direction. The coach uses it to judge
the diagnosis and must never reveal, quote, or leak it by confirming or denying guesses
against it.

### The unlock

`unlock_editor` (`orchestration/tools/pair.py`) is the **only** unlock path in the codebase,
and it is irreversible for the session. It is offered on every broken-code session regardless
of whether the exercise has hidden tests — gating it on tests once made a test-less exercise
impossible to finish, since the student would diagnose correctly, be told to go ahead, and
watch the editor stay shut.

The unlocked state is persisted as a hidden `[EDITOR UNLOCKED]` breadcrumb message: it survives
reconnects and restarts, and is kept out of both the chat display and the LLM context. The
server also enforces the lock independently — a run attempted before the unlock is refused with
*"Submit a sound diagnosis before running the code."* — so a hand-rolled client cannot skip the
gate.

### How the coach responds to each part

- **Intent wrong** → ask a question about a construct they have misread ("What does the loop
  variable take as values on the last iteration?"). Never state the correct intent.
- **Bug wrong** → do **not** confirm or deny *where* it is. "That's not the issue" locates the
  bug by elimination. The coach acknowledges the reasoning and hands over the least revealing
  next step — run something, trace a few iterations, add a print — without saying what they
  will find. Correcting a plain factual misconception ("negative indices are valid in Python")
  is fine; naming or describing the faulty construct is not.
- **Fix implausible** → ask them to reconcile it with their own diagnosis, and do not unlock.
- **Fix sound** → unlock. The manager's stated fix is *one* correct answer, not the only one:
  any fix that would work and follows from the student's own sound diagnosis is accepted, even
  if the coach would have written it more neatly. A tidier alternative is deliberately withheld
  at this moment — to an unsure student, "there's a simpler way" reads as "you got it wrong",
  and they abandon a working fix to guess at the coach's. It can be raised once theirs is in
  and passing.

The student may revise and resubmit the diagnosis form as many times as they need.

### After the unlock

The coach never writes the corrected code, not even one line; it describes categories ("the
loop bound"). When the exercise has hidden tests, their full source is in the coach's prompt
and the private `run_hidden_tests` tool is offered — to be used when the student claims it is
fixed or when a regression is suspected, with failures translated into a targeted question
about the failing behaviour, never into test source or raw output.

A fix that passes the tests without a sound diagnosis is explicitly **not done**: the coach
asks the student to explain why the original code produced the symptom before congratulating
them. On success it asks one consolidation question that transfers the lesson ("Where else
would this same off-pattern bite you?").

### Custom exercises on the student's own code

The mentor can create broken-code exercises, including the high-value **inject-a-bug** variant:
it pulls code the student wrote in an earlier session (`get_exercise_code`), plants a bug in
it, and builds the exercise around that. The answer key must describe the injected bug — not
any unrelated weaknesses that were already in their code.

## 4. What the summarizer extracts

Standard pipeline, **warm-up floor of one human turn**. Broken code is convergent: it reaches a
verifiable correct/incorrect state quickly, so any genuine attempt is worth capturing, and a
fast correct solve is high-value evidence rather than noise.

The extractor's framing for this kind names the diagnosis explicitly: the human is a student
diagnosing and fixing a deliberately planted bug; the coach knows the answer key but never
reveals it, so **persona hints are not USER evidence**; the `[DIAGNOSIS]` message is the
student's own structured claim, and its correctness against the exercise notes is primary
evidence. Hidden-test passes are functional signals only — a sound diagnosis in the student's
own words is required for mastery.

That last clause is the whole design in one sentence. A student can reach passing tests by
trial and error; the `debugs / corrects` verb standard caps exactly that at `partial`.

### Completion

`Summarizer._normalize_exercise_outcome_by_kind` treats broken code like pair coding: with
hidden tests configured, a `completed` verdict requires the **latest** hidden-test run to have
passed, and anything else is rewritten down to `in_progress`. Without hidden tests there is no
deterministic definition, and the card falls back to the targeted-criteria roll-up.

Ticking completion criteria overrides both, and is the better instrument when what you mean by
"done" is a sound diagnosis rather than a green test run.

## 5. Authoring checklist

1. Plant **exactly one** realistic bug — an off-by-one, a wrong boundary or comparison, a
   mutated default argument, swapped arguments, a wrong variable. Never a syntax error, never
   two bugs, and everything else about the program correct.
2. Put the bug **on the concept** your criteria name. A criterion the bug does not touch will
   never be observed.
3. Write the **answer key** (manager prompt) in the same three terms as the student's form:
   intent, bug, fix.
4. Write **hidden tests that fail on the buggy starter and pass once fixed**. Tests that already
   pass on the buggy starter mean the bug is undetectable and the exercise collapses. When the
   *mentor* creates a broken-code exercise this is checked automatically and the creation is
   refused; from the manager form it is not, so use the form's hidden-test diagnostics to run
   them against the buggy starter yourself before publishing.
5. Set the scene in the description **without revealing the intent or the bug**; stating the
   intent is the student's first task.
6. Build the program around a **function** so the tests can call it with several inputs.
