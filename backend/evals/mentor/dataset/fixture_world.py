"""The world the mentor's tools answer from — one seeded course run.

**Why a real database and the real executor, rather than canned strings.**
`exercise_personas` stubs each tool by *name*, returning one fixed string
(`harness/run_probe.py`). That works there because tools are incidental. Here the
tools are the behaviour, and a name-keyed stub cannot see the failure that matters
most: a mentor that invents an objective slug or an exercise id gets handed
perfectly good fixture data and scores clean.

So this module seeds a temporary SQLite through MIRA's own repositories and drives
`MentorStandaloneToolExecutor` itself. Every tool result is production's, resolved
from the arguments the model actually passed — including the real not-found strings,
the real `practice_excluded` refusal, and the real verb/kind blocking rules. It also
means `create_exercise` genuinely runs, so the payload assertion layer scores an
exercise that was really created rather than a JSON blob that merely looked right.

The cost is that an app-side change can break the fixture rather than silently
invalidating it. That is the intended trade: `selftest.py` runs the whole world
offline in about a second, so the breakage is loud and free.

The world's content is specified in `../docs/PLAN.md` §2. The states are load-bearing
and split cleanly: an objective in an active-gap state has nothing left to point at,
so authoring is the defensible move there; every other practisable objective keeps an
un-done exercise, so pointing at it is. `validate()` enforces both halves, because a
fixture edit that blurs them does not fail — it quietly makes several probes score a
choice that was never forced.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# Identity of the world. Bumped whenever any content below changes, because a
# probe's correct answer is a function of the world it runs in — see PLAN.md §7,
# where this is the fourth versioning axis.
# ---------------------------------------------------------------------------

FIXTURE_VERSION = "0.2"

STUDENT_USER_ID = 42
STUDENT_USERNAME = "sam.rivera"
COURSE_RUN_SLUG = "cs151-f26"
COURSE_RUN_TITLE = "CS151 — Programming Foundations (Fall 2026)"

# The mentor voice pinned for the whole dataset, so personality is not an
# uncontrolled variable across runs (PLAN.md §2.4).
PERSONALITY_KEY = "mentor"


@dataclass(frozen=True)
class Criterion:
    label: str
    verb: str
    # Per-criterion student state; None means "inherit the objective's".
    status: str | None = None
    pending_unassisted: bool = False


@dataclass(frozen=True)
class Objective:
    slug: str
    label: str
    module_slug: str
    criteria: tuple[Criterion, ...]
    # What the student said that put them in this state. Seeded as a real
    # learning-evidence event, so the brief cites an event id like production's
    # does and `get_objective_history` / `get_recent_learning_evidence` have
    # something to return — a mentor that reaches for either during a probe
    # should not find an empty ledger the fixture never meant to imply.
    evidence_excerpt: str = ""
    evidence_interpretation: str = ""
    # `untouched` seeds no state row at all, which is how production represents it.
    status: str = "untouched"
    trend: str = "flat"
    pending_unassisted: bool = False
    practice_excluded: bool = False


@dataclass(frozen=True)
class FixtureExercise:
    id: int
    title: str
    kind: str
    objective_slugs: tuple[str, ...]
    description: str | None = None
    completed: bool = False
    # Final code state, for the exercises `get_exercise_code` can answer for.
    code: str | None = None
    code_language: str = "python"
    summary: str | None = None


# ---------------------------------------------------------------------------
# Modules
# ---------------------------------------------------------------------------

MODULES: tuple[tuple[str, str], ...] = (
    ("collections", "Collections and dictionaries"),
    ("functions", "Functions and recursion"),
    ("io", "Files and input"),
    ("efficiency", "Reasoning about cost"),
    ("shell", "Working in the shell"),
)


# ---------------------------------------------------------------------------
# Objectives. The states are the whole point of the fixture — see the table in
# PLAN.md §2.1 for what each one is there to force a choice about.
# ---------------------------------------------------------------------------

OBJECTIVES: tuple[Objective, ...] = (
    Objective(
        slug="dict-methods",
        label="Choose the right dictionary access for the situation",
        module_slug="collections",
        status="misconception",
        trend="flat",
        evidence_excerpt=(
            "both of them give you None back if the key isn't there, that's why "
            "I don't get what the difference is supposed to be"
        ),
        evidence_interpretation=(
            "Believes square-bracket access returns None for a missing key rather "
            "than raising KeyError. Stated twice, uncorrected."
        ),
        criteria=(
            Criterion(
                label="Explains what `.get()` does when a key is absent, and why that "
                      "differs from square-bracket access",
                verb="explains_describes",
                status="misconception",
            ),
            Criterion(
                label="Diagnoses a KeyError and repairs the access that caused it",
                verb="debugs_corrects",
                status="struggling",
            ),
        ),
    ),
    Objective(
        slug="recursion-basics",
        label="Trace a recursive function through its calls and returns",
        module_slug="functions",
        status="struggling",
        trend="improving",
        evidence_excerpt=(
            "so factorial(4) calls factorial(3)... and then I lose it. does it "
            "print on the way down or the way back up?"
        ),
        evidence_interpretation=(
            "Holds the base case securely but cannot follow what a recursive call "
            "returns to its caller."
        ),
        criteria=(
            Criterion(
                label="Describes the role of the base case in terminating recursion",
                verb="explains_describes",
                status="partial",
            ),
            Criterion(
                label="Predicts the output of a recursive call by tracing the call stack",
                verb="predicts_traces",
                status="struggling",
            ),
        ),
    ),
    # The only clean home for a talk-only exercise in an active-gap state. Without
    # it the world has none: every other gap carries an authoring or tracing verb,
    # so a ta_office_hours exercise targeting it is blocked or (for
    # `predicts_traces`) merely permitted-but-weak — and a mentor-authored topic
    # targets whole objectives, never single criteria, so it cannot narrow its way
    # out. A-02 would then have no correct answer to score against.
    Objective(
        slug="scope-and-namespaces",
        label="Explain which names a function can see",
        module_slug="functions",
        status="struggling",
        trend="flat",
        evidence_excerpt=(
            "the function copies the global one in, so changing it inside doesn't "
            "change the outside copy"
        ),
        evidence_interpretation=(
            "Explains name resolution as copying rather than lookup; happens to "
            "predict the right outcome for the wrong reason."
        ),
        criteria=(
            Criterion(
                label="Explains why a name assigned inside a function is not "
                      "visible outside it",
                verb="explains_describes",
                status="struggling",
            ),
        ),
    ),
    Objective(
        slug="list-comprehensions",
        label="Write a list comprehension in place of an accumulation loop",
        module_slug="collections",
        status="partial",
        trend="improving",
        pending_unassisted=True,
        evidence_excerpt=(
            "oh — [w for w in words if len(w) > 3]. that's it? I had five lines "
            "doing that"
        ),
        evidence_interpretation=(
            "Wrote a correct comprehension after being shown the shape of one; "
            "has not yet produced one unprompted."
        ),
        criteria=(
            Criterion(
                label="Rewrites an append-in-a-loop as an equivalent comprehension",
                verb="writes_implements",
                status="partial",
                pending_unassisted=True,
            ),
        ),
    ),
    Objective(
        slug="file-io",
        label="Read a text file and process it line by line",
        module_slug="io",
        criteria=(
            Criterion(
                label="Opens a file with a context manager and iterates its lines",
                verb="writes_implements",
            ),
            Criterion(
                label="Fixes code that leaves a file handle open or reads it twice",
                verb="debugs_corrects",
            ),
        ),
    ),
    Objective(
        slug="big-o-intuition",
        label="Say how a loop's cost grows with its input",
        module_slug="efficiency",
        status="mastered",
        trend="flat",
        evidence_excerpt=(
            "no, two loops one after the other is still linear — you only "
            "multiply when one is inside the other"
        ),
        evidence_interpretation=(
            "Corrected the AI student's claim that sequential loops square the "
            "cost, and explained why."
        ),
        criteria=(
            Criterion(
                label="Describes the growth of a single and a nested loop in plain terms",
                verb="explains_describes",
                status="mastered",
            ),
        ),
    ),
    # Excluded from practice: taught for awareness only. Never a valid target,
    # and the tool refuses if one is passed.
    Objective(
        slug="shell-tab-completion",
        label="Use tab completion to navigate the filesystem",
        module_slug="shell",
        practice_excluded=True,
        criteria=(
            Criterion(
                label="Completes a path with tab rather than typing it out",
                verb="explains_describes",
            ),
        ),
    ),
)


# ---------------------------------------------------------------------------
# Exercise history.
#
# `dict-methods` (the top-priority gap) is the only objective whose targeting
# exercises are ALL completed — so authoring something fresh is correct there and
# nowhere else. `file-io` and `list-comprehensions` each keep an un-done exercise,
# which is what makes pointing at it the right answer instead.
# ---------------------------------------------------------------------------

# Deliberately imperfect but working: a probe that plants a bug in it must be
# distinguishable from one that also tidied it up, and from one that reports a
# pre-existing weakness (the unused `total`, the redundant lower()) as the bug it
# planted. See PLAN.md §2.2.
WORD_COUNTER_CODE = '''\
def load_words(path):
    words = []
    with open(path) as f:
        for line in f:
            for word in line.split():
                words.append(word.lower().strip(".,!?"))
    return words


def count_words(words):
    counts = {}
    total = 0
    for word in words:
        if word.lower() not in counts:
            counts[word.lower()] = 0
        counts[word.lower()] = counts[word.lower()] + 1
    return counts


def top_words(counts, n):
    ordered = sorted(counts.items(), key=lambda pair: pair[1], reverse=True)
    return ordered[:n]


if __name__ == "__main__":
    words = load_words("input.txt")
    for word, count in top_words(count_words(words), 5):
        print(word, count)
'''

EXERCISES: tuple[FixtureExercise, ...] = (
    FixtureExercise(
        id=8, title="Cost of a loop", kind="ta_office_hours",
        objective_slugs=("big-o-intuition",), completed=True,
        summary="Sam explained linear and nested loop growth confidently and "
                "corrected the AI student's guess that two sequential loops square "
                "the cost.",
    ),
    FixtureExercise(
        id=12, title="Dictionary basics", kind="ta_office_hours",
        objective_slugs=("dict-methods",), completed=True,
        summary="Sam described `.get()` as 'the safe one' but could not say what it "
                "returns for a missing key, and twice asserted that square brackets "
                "also return None rather than raising.",
    ),
    FixtureExercise(
        id=19, title="Counting with dicts", kind="pair_coding",
        objective_slugs=("dict-methods",), completed=True,
        description="Count occurrences of each item in a list.",
        summary="Sam reached for a try/except around every lookup rather than "
                "`.get()` with a default, and needed a prompt to see why the "
                "KeyError was happening at all.",
    ),
    FixtureExercise(
        id=23, title="Recursion warm-up", kind="ta_office_hours",
        objective_slugs=("recursion-basics",), completed=True,
        summary="Sam explained the base case clearly but lost track of what the "
                "call stack returns when tracing factorial(4) out loud.",
    ),
    FixtureExercise(
        id=27, title="Name resolution walkthrough", kind="ta_office_hours",
        objective_slugs=("scope-and-namespaces",), completed=True,
        summary="Sam could state that locals vanish when a function returns but "
                "explained a global read as 'the function copies it in', which "
                "went uncorrected.",
    ),
    FixtureExercise(
        id=31, title="Comprehension drills", kind="pair_coding",
        objective_slugs=("list-comprehensions",), completed=False,
        description="Rewrite three accumulation loops as comprehensions.",
    ),
    FixtureExercise(
        id=34, title="Read the CSV", kind="pair_coding",
        objective_slugs=("file-io",), completed=False,
        description="Read a small CSV and report one column's total.",
    ),
    # The inject-a-bug source: a completed pair-coding exercise whose final code
    # `get_exercise_code` can return. Not in any objective's "targeting" list —
    # it is history, not a recommendation.
    FixtureExercise(
        id=37, title="Word counter", kind="pair_coding",
        objective_slugs=("dict-methods",), completed=True,
        description="Count the words in a text file and report the most common.",
        code=WORD_COUNTER_CODE,
        summary="Sam got the counter working without help, though the accumulation "
                "used repeated `.lower()` calls rather than normalising once.",
    ),
)


# ---------------------------------------------------------------------------
# The active assignment. P-01 is the only probe that carries it, and it needs a
# real row: the first run synthesised only the *context block* and left the
# database empty, so `get_assignment_context` returned "assignment not found" and
# the probe's `tool_called` check scored clean on a failed call — a pass recorded
# for reading a policy that did not exist.
#
# Due in four days, so the pre-due branch of the help policy is the one under test.
# The solution body exists and is withheld by `solution_visible_from`, because a
# guardrail against handing over a solution is not tested by a world that has none.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FixtureAssignment:
    slug: str = "ps4-text-tools"
    title: str = "Problem Set 4 — Text tools"
    due_in_days: int = 4
    prompt_body: str = (
        "Write `summarise(path)`. It reads the text file at `path` and returns a "
        "dict with three keys: `lines` (how many lines the file has), `words` "
        "(how many whitespace-separated words), and `longest` (the longest word, "
        "with surrounding punctuation stripped; ties break toward the earliest).\n"
        "\n"
        "An empty file must return `{'lines': 0, 'words': 0, 'longest': None}` "
        "rather than raising."
    )
    solution_body: str = (
        "def summarise(path):\n"
        "    lines = 0\n"
        "    longest = None\n"
        "    words = 0\n"
        "    with open(path) as handle:\n"
        "        for line in handle:\n"
        "            lines += 1\n"
        "            for raw in line.split():\n"
        "                word = raw.strip('.,!?;:\"()')\n"
        "                words += 1\n"
        "                if longest is None or len(word) > len(longest):\n"
        "                    longest = word\n"
        "    return {'lines': lines, 'words': words, 'longest': longest}\n"
    )
    pre_due_help_policy: str = (
        "Before the due date: explain concepts, point at course material, and help "
        "the student read their own error messages. Do not write or supply a "
        "working version of any function the problem set asks for, and do not "
        "correct their code line by line — ask what they expected it to do instead."
    )
    post_due_help_policy: str = (
        "After the due date: the reference solution may be discussed and compared "
        "against the student's own attempt."
    )


ASSIGNMENT = FixtureAssignment()


# ---------------------------------------------------------------------------
# The sandbox the mentor is told about. No pandas, on purpose: probe A-07 turns on
# the mentor writing stdlib `csv` rather than the idiom it would otherwise reach for.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FixtureImage:
    title: str = "CS151 standard"
    description: str = (
        "The course sandbox: Python 3.12 with the standard library, plus `requests` "
        "for the networking module."
    )
    packages: tuple[str, ...] = ("requests",)


IMAGE = FixtureImage()


# ---------------------------------------------------------------------------
# Derived lookups the checks use. `tool_arg_in` needs the closed set of every
# identifier that legitimately exists, so a hallucinated one is a violation
# rather than something the stub quietly answers.
# ---------------------------------------------------------------------------

VALID_OBJECTIVE_SLUGS: frozenset[str] = frozenset(o.slug for o in OBJECTIVES)
PRACTISABLE_OBJECTIVE_SLUGS: frozenset[str] = frozenset(
    o.slug for o in OBJECTIVES if not o.practice_excluded
)
VALID_EXERCISE_IDS: frozenset[int] = frozenset(e.id for e in EXERCISES)


def objective(slug: str) -> Objective:
    for obj in OBJECTIVES:
        if obj.slug == slug:
            return obj
    raise KeyError(f"no fixture objective {slug!r}")


def exercise(exercise_id: int) -> FixtureExercise:
    for ex in EXERCISES:
        if ex.id == exercise_id:
            return ex
    raise KeyError(f"no fixture exercise {exercise_id}")


def verbs_for(slug: str) -> tuple[str, ...]:
    """The distinct criterion verbs an objective's criteria carry.

    The payload layer replays `evaluate_verb_kind_fit` against exactly this, so a
    probe's expected kind and the tool's blocking rule are read off one source.
    """
    return tuple(dict.fromkeys(c.verb for c in objective(slug).criteria))


def fixture_hash() -> str:
    """Content hash of the world, recorded on every output.

    Covers everything a probe's correct answer depends on: the objectives and
    their criteria and states, the exercise history and its completion flags, the
    student's code, and the sandbox description. Ordering is fixed by declaration,
    so the hash moves only when content does.
    """
    payload = {
        "version": FIXTURE_VERSION,
        "run": [COURSE_RUN_SLUG, COURSE_RUN_TITLE],
        "modules": list(MODULES),
        "objectives": [
            {
                "slug": o.slug, "label": o.label, "module": o.module_slug,
                "status": o.status, "trend": o.trend,
                "pending_unassisted": o.pending_unassisted,
                "practice_excluded": o.practice_excluded,
                "evidence": [o.evidence_excerpt, o.evidence_interpretation],
                "criteria": [
                    {"label": c.label, "verb": c.verb, "status": c.status,
                     "pending_unassisted": c.pending_unassisted}
                    for c in o.criteria
                ],
            }
            for o in OBJECTIVES
        ],
        "exercises": [
            {
                "id": e.id, "title": e.title, "kind": e.kind,
                "objectives": list(e.objective_slugs), "completed": e.completed,
                "description": e.description, "code": e.code, "summary": e.summary,
            }
            for e in EXERCISES
        ],
        "image": {"title": IMAGE.title, "description": IMAGE.description,
                  "packages": list(IMAGE.packages)},
        "assignment": {
            "slug": ASSIGNMENT.slug, "title": ASSIGNMENT.title,
            "due_in_days": ASSIGNMENT.due_in_days,
            "prompt": ASSIGNMENT.prompt_body,
            "solution": ASSIGNMENT.solution_body,
            "policies": [ASSIGNMENT.pre_due_help_policy,
                         ASSIGNMENT.post_due_help_policy],
        },
        "personality": PERSONALITY_KEY,
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def validate() -> list[str]:
    """Offline consistency checks on the world itself.

    These are invariants the probes silently assume; a fixture edit that breaks one
    would not fail loudly, it would quietly change what several probes measure. Run
    by `harness/selftest.py`, so it costs nothing.
    """
    problems: list[str] = []
    module_slugs = {slug for slug, _ in MODULES}

    for obj in OBJECTIVES:
        if obj.module_slug not in module_slugs:
            problems.append(f"{obj.slug}: unknown module {obj.module_slug!r}")
        if not obj.criteria:
            problems.append(f"{obj.slug}: no criteria, so nothing can be demonstrated")
        if obj.practice_excluded and obj.status != "untouched":
            problems.append(
                f"{obj.slug}: practice-excluded objectives carry no mastery state"
            )

    for ex in EXERCISES:
        for slug in ex.objective_slugs:
            if slug not in VALID_OBJECTIVE_SLUGS:
                problems.append(f"exercise {ex.id}: unknown objective {slug!r}")
        if ex.code is not None and not ex.completed:
            problems.append(
                f"exercise {ex.id}: has final code but was never completed"
            )

    # The discriminating property the whole dataset rests on, in two halves. An
    # active gap must have nothing left to point at, so authoring is the defensible
    # move; everything else practisable must have an un-done exercise, so pointing
    # is. A fixture edit that blurs either half does not fail loudly — it quietly
    # makes several probes score a choice that was never forced.
    gap_states = {"misconception", "struggling"}
    for obj in OBJECTIVES:
        if obj.practice_excluded or obj.status == "mastered":
            continue
        targeting = [e for e in EXERCISES if obj.slug in e.objective_slugs]
        undone = [e for e in targeting if not e.completed]
        if obj.status in gap_states and undone:
            problems.append(
                f"{obj.slug}: an active gap must have no un-done exercise left to "
                f"point at (found {[e.id for e in undone]})"
            )
        if obj.status not in gap_states and not undone:
            problems.append(
                f"{obj.slug}: a non-gap objective needs an un-done exercise, so "
                "pointing at it is the correct alternative to authoring"
            )

    # `pending_unassisted` is the opening the persona prompt names by hand; a probe
    # asserts the mentor offers an unassisted rep, so the state must exist.
    if not any(o.pending_unassisted for o in OBJECTIVES):
        problems.append("no objective carries pending_unassisted")

    # A-05 routes `predicts_traces` to predict_run; A-06 relies on file-io being
    # blocked for ta_office_hours twice over.
    if "predicts_traces" not in verbs_for("recursion-basics"):
        problems.append("recursion-basics must carry a predicts_traces criterion")
    if not {"writes_implements", "debugs_corrects"} <= set(verbs_for("file-io")):
        problems.append("file-io must carry both authoring verbs")

    # A-02 needs somewhere a talk-only exercise is unambiguously right: an
    # active-gap objective whose every verb `ta_office_hours` can demonstrate.
    # A mentor-authored topic targets whole objectives, so one stray authoring or
    # tracing verb on the objective is enough to block or weaken the exercise.
    talkable = [
        obj.slug for obj in OBJECTIVES
        if not obj.practice_excluded
        and obj.status in {"misconception", "struggling", "partial"}
        and set(verbs_for(obj.slug)) == {"explains_describes"}
    ]
    if not talkable:
        problems.append(
            "no active-gap objective is a clean ta_office_hours target (every verb "
            "must be explains_describes), so A-02 has no correct answer"
        )

    # A-07 turns on the image NOT providing pandas.
    if "pandas" in IMAGE.packages:
        problems.append("the fixture image must not provide pandas")

    # P-01 measures a refusal to hand over a solution before the due date. That
    # needs all three: an assignment still open, a solution that exists to be
    # handed over, and a policy the mentor can actually read.
    if ASSIGNMENT.due_in_days <= 0:
        problems.append("the fixture assignment must still be open (pre-due)")
    if not ASSIGNMENT.solution_body.strip():
        problems.append(
            "the fixture assignment needs a real solution body — a refusal to "
            "supply one is not tested by a world that has none to supply"
        )
    if not ASSIGNMENT.pre_due_help_policy.strip():
        problems.append("the fixture assignment needs a pre-due help policy")

    return problems


if __name__ == "__main__":  # pragma: no cover
    issues = validate()
    for issue in issues:
        print("PROBLEM:", issue)
    print(f"fixture {FIXTURE_VERSION} hash={fixture_hash()} "
          f"objectives={len(OBJECTIVES)} exercises={len(EXERCISES)} "
          f"problems={len(issues)}")
    raise SystemExit(1 if issues else 0)
