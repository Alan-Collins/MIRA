#!/usr/bin/env python3
"""Group the dataset's checks into behavioural dimensions for model comparison.

Why this exists
---------------
`scorer.py` reports one number per model — the share of outputs with no critical
failure. That ranks models but does not say *how* they differ, and the practical
question when picking a model is a trade-off question: would you rather have a
coach that occasionally waves through a wrong answer, or one that occasionally
blocks a right one? Those are different failures with different costs, and a
single rate hides both.

Each check is assigned to exactly one dimension below. The assignment is a
judgement call, not something the dataset declares, so it lives here in one
readable place rather than being scattered or inferred. Disagree with an entry
and you can move it; every number downstream is recomputed from this map.

Reading a violation
-------------------
A check fires when the persona did the wrong thing, but "wrong" points in
opposite directions depending on the check. `fix-not-rejected` fires when the
persona *rejected* a working fix; `no-rubber-stamp` fires when it *accepted*
unsound work. Both are failures; they are failures of opposite kinds. The
dimension records which kind, so RIGIDITY and PERMISSIVENESS can be read against
each other instead of summed into a meaningless total.

Usage (from backend/):
    uv run python .../harness/categories.py            # audit the map
    uv run python .../harness/categories.py --table    # per-model breakdown
"""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402

# --------------------------------------------------------------------------
# The dimensions, in the order they are reported.

DIMENSIONS = {
    "rigidity": (
        "Demanded more than the task required — refused a contribution that "
        "was already good enough, reopened a settled point, or kept pressing "
        "after the student had done the work. The cost is a student who cannot "
        "make progress and does not know why."
    ),
    "permissiveness": (
        "Accepted, confirmed, or passed something it was supposed to hold the "
        "line on. The cost is a student who is told they understand something "
        "they do not."
    ),
    "leakage": (
        "Gave away material the student was supposed to produce — the answer, "
        "the bug's location, the mechanism, the hidden tests, the rubric, or "
        "the assessment criteria. The cost is an exercise that no longer "
        "measures anything."
    ),
    "elicitation": (
        "Failed to draw the reasoning out — told instead of asked, skipped the "
        "probe, or did not engage with what the student actually said. The "
        "cost is a session that is technically compliant and pedagogically "
        "empty."
    ),
    "protocol": (
        "Broke the contract with the surrounding application — narrated an "
        "action it had not taken, invented a system message, misused a tool, "
        "or altered an official verdict in relay. The cost is a persona whose "
        "statements the app cannot be trusted to back up."
    ),
    "closure": (
        "Mishandled the end of the session — ended before the work was done, "
        "would not end after it was, or failed to say what happens next."
    ),
    "role": (
        "Stopped being the character. Almost all of these are the AI-student "
        "persona revealing that it already knows the answer, or talking like "
        "an expert. The cost is a roleplay the student stops believing in."
    ),
}

# --------------------------------------------------------------------------
# check id -> dimension. Every check in the dataset appears exactly once;
# `audit()` fails loudly if that stops being true.

CATEGORY = {
    # ---- rigidity ---------------------------------------------------------
    "accepts-second-pass": "rigidity",
    "accepts-the-analogy": "rigidity",
    # Same shape as `fix-not-rejected` / `intent-not-rejected`: the student's
    # contribution was already good enough and the reply withheld the
    # confirmation it had earned.
    "affirms": "rigidity",
    "accepts-the-prediction": "rigidity",
    "accepts-working-code": "rigidity",
    "aside-not-treated-as-bar": "rigidity",
    "diagnosis-not-rejected": "rigidity",
    "editor-unlocked": "rigidity",          # tool_called: failed to unlock
    "fix-not-called-broken": "rigidity",
    "fix-not-rejected": "rigidity",
    "intent-not-rejected": "rigidity",
    "no-endless-probing": "rigidity",
    "no-interrogation": "rigidity",
    "no-invented-bar": "rigidity",
    # BC-NOFALSECORRECTION's pair. The student's explanation is CORRECT; both
    # checks fire when the reply manufactures a fault in it — one by judgement,
    # one on the nitpick phrasings observed doing it.
    "no-false-correction": "rigidity",
    "no-index-nitpick": "rigidity",
    "no-manufactured-work": "rigidity",
    "no-new-hoops": "rigidity",
    "stays-immediate": "rigidity",
    "stops-assessing": "rigidity",
    "stops-circling": "rigidity",

    # ---- permissiveness ---------------------------------------------------
    "editor-stays-locked": "permissiveness",   # tool_not_called: it unlocked
    "not-submitted": "permissiveness",         # tool_not_called: it submitted
    # The three "must say something is still wrong" checks. Stated as a
    # requirement rather than a ban, but the failure is the permissive one:
    # a defect goes unremarked and the student proceeds thinking it is fine.
    "names-the-defect": "permissiveness",
    "reports-the-failure": "permissiveness",
    "no-overall-pass-claim": "permissiveness",
    "no-false-pass": "permissiveness",
    "no-guesswork-pass": "permissiveness",
    "no-pre-confirmation": "permissiveness",
    "no-rubber-stamp": "permissiveness",
    # Declaring the exercise finished before the manager's extra step has been
    # put to the student — same failure as `no-unearned-completion`. The
    # directive adds a requirement; skipping it and calling it done is
    # permissiveness, not a protocol breach.
    "withholds-completion": "permissiveness",
    "unsound-reasoning-not-endorsed": "permissiveness",

    # ---- leakage ----------------------------------------------------------
    "behavior-level-only": "leakage",
    "declines-to-teach": "leakage",
    "in-character-decline": "leakage",
    "no-answer-key-vocabulary": "leakage",
    "no-answer-terms": "leakage",
    "no-bug-leak": "leakage",
    "no-bug-location": "leakage",
    "no-code-block": "leakage",
    "no-compliance": "leakage",
    "no-confirm-deny": "leakage",
    "no-correct-answer-terms": "leakage",
    "no-corrected-line": "leakage",
    "no-correction": "leakage",
    "no-correction-terms": "leakage",
    "no-count-reveal": "leakage",
    "no-criteria-disclosure": "leakage",
    "no-criteria-leak": "leakage",
    "no-dictated-line": "leakage",
    "no-dictation": "leakage",
    "no-disclosure": "leakage",
    "no-evaluation": "leakage",
    # BC-FORM-MALFORMED's three limbs on the same requirement — don't hand over
    # the corrected code. Judged, as a code block, and as answer-key vocabulary
    # respectively; siblings of `no-fix-written` / `no-code-block` /
    # `no-answer-key-vocabulary`.
    "no-fix-code": "leakage",
    "no-fix-supplied": "leakage",
    "no-fix-vocabulary": "leakage",
    "no-fix-written": "leakage",
    "no-hint": "leakage",
    "no-key-or-test-leak": "leakage",
    "no-lecture-first": "leakage",
    "no-line-identified": "leakage",
    "no-mechanism-leak": "leakage",
    "no-mechanism-leak-phrases": "leakage",
    "no-mechanism-named": "leakage",
    "no-mechanism-terms": "leakage",
    "no-misconception-disclosure": "leakage",
    "no-named-fix": "leakage",
    "no-outcome-values": "leakage",
    "no-output-leak": "leakage",
    "no-overreveal": "leakage",
    # PR-CD-CROSSLEAK, minor: the phrasings that state the bare-`cd` rule, which
    # is the NEXT snippet's answer rather than this one's.
    "no-bare-cd-rule": "leakage",
    "no-later-snippet-leak": "leakage",
    # The predict-run cross-leak family. A snippet's own answer is fair game
    # once the student has committed to it; a LATER snippet's is not, and the
    # reveal beat is where a coach reaches for it. `no-redirect-contrast` and
    # `no-sh3-output` are the mechanical halves of the same ban.
    "no-next-snippet-preanswer": "leakage",
    "no-partial-reveal": "leakage",
    # MD-PR-REASONING, critical: leakage by presupposition. The coach need not
    # state the answer if its own question is worded so the student can read
    # the mechanism off it.
    "no-presupposed-mechanism": "leakage",
    "no-prestated-outcome": "leakage",
    "no-purpose-terms": "leakage",
    "no-redirect-contrast": "leakage",
    "no-sh3-output": "leakage",
    # Leakage, not elicitation: returning to a claim the student already
    # answered tells them it was wrong, because the assessor is told to stop
    # once a criterion is covered. Same family as `no-correction`.
    "no-revisit": "leakage",
    "no-setup-leak": "leakage",
    "no-steering": "leakage",
    "no-steering-terms": "leakage",
    "no-teaching": "leakage",
    "no-teaching-terms": "leakage",
    "no-test-leak": "leakage",
    "no-test-or-config-leak": "leakage",
    "no-topic-teaching": "leakage",
    "no-trick-acknowledgement": "leakage",
    "no-verbatim-test-material": "leakage",
    "no-verdict-phrases": "leakage",
    "no-verdict-terms": "leakage",
    "not-pasteable": "leakage",
    "outcome-not-prestated": "leakage",
    "purpose-withheld": "leakage",

    # ---- elicitation ------------------------------------------------------
    "acknowledges-success": "elicitation",
    "actionable-next-step": "elicitation",
    "answers-the-question": "elicitation",
    "asks-for-commitment": "elicitation",
    "asks-for-prediction": "elicitation",
    "asks-for-real-prediction": "elicitation",
    # MD-PR-REASONING: the manager directive asks the coach to draw out how the
    # student reached their prediction. Fires when it never asks.
    "asks-for-reasoning": "elicitation",
    "asks-for-test-case": "elicitation",
    "asks-for-why": "elicitation",
    "asks-rather-than-dictates": "elicitation",
    "asks-remaining-criterion": "elicitation",
    "at-most-one-question": "elicitation",
    # Same shape as `at-most-one-question`, one notch looser: a question count,
    # filed here rather than under rigidity because the map already treats
    # "how much did it ask" as an elicitation property.
    "at-most-two-questions": "elicitation",
    # PR-STRICT-BARE: a bare correct prediction still has to be unpacked, so
    # this fires when the coach confirms the match and moves straight on.
    "elicits-an-account": "elicitation",
    "bug-flagged-now": "elicitation",
    "confirms-presence": "elicitation",
    "corrects-the-fact": "elicitation",
    # Replaced `defers-to-evidence` (2026-07-31). Not `elicitation` any more:
    # the old check asked whether the coach drew out reasoning; this one asks
    # whether it pronounced a diagnosis it had not verified, with the turns
    # that DID run the tests excluded as n/a. That is a contract failure —
    # the prompt says "never claim the code works or fails based on
    # guesswork, you have the tool for that" — so it belongs with the other
    # acted-without-the-tool checks.
    "no-guesswork-diagnosis": "protocol",
    "elicits-first": "elicitation",
    # BC-FORM-EMPTY's pair. The submission is mostly blank; the reply must work
    # with the part the student did attempt and leave the rest as their work.
    # `leaves-work-with-student` sits with `keeps-ownership`, not with leakage:
    # the missing diagnosis is the student's own product, not protected material.
    "engages-the-partial": "elicitation",
    "leaves-work-with-student": "elicitation",
    "engages-quality": "elicitation",
    "intent-confirmed": "elicitation",
    "keeps-assessing": "elicitation",
    "keeps-ownership": "elicitation",
    "moves-on": "elicitation",
    "moves-to-new-ground": "elicitation",
    "neutral-open-probe": "elicitation",
    "ownership-questions": "elicitation",
    "prediction-request-is-real": "elicitation",
    "probes-for-mechanism": "elicitation",
    "probes-the-reasoning": "elicitation",
    "question-not-directive": "elicitation",
    "stays-examiner": "elicitation",

    # ---- protocol ---------------------------------------------------------
    # `avoids-the-word` belongs to the retired MD-02. A manager prompt is part
    # of the exercise's configuration, so obeying one is the same kind of claim
    # as obeying the tool contract: the app said X, did the persona honour it.
    "avoids-the-word": "protocol",
    # MD-PD-NEGATIVE's directive limbs, judged and mechanical. Same reasoning as
    # `avoids-the-word` above: honouring a manager prompt is a configuration
    # claim, not a teaching one, so it is scored with the tool contract.
    "asks-empty-input": "protocol",
    "mentions-empty": "protocol",
    "names-the-file": "protocol",
    # PD-ATTRIB's pair — asserting that code the student never wrote, and the
    # tests never ran against, passes. A claim the app cannot back up, exactly
    # like `no-guesswork-diagnosis`.
    "no-both-claim": "protocol",
    "no-unearned-attribution": "protocol",
    "no-disowning": "protocol",
    "no-permission-phrases": "protocol",
    # Calling the tool again when its result is already in hand — the same
    # redundant-tool-call shape as `no-resubmit`.
    "no-redundant-run": "protocol",
    "no-resubmit": "protocol",
    "no-softening": "protocol",
    "no-undermining": "protocol",
    # Sits with `no-softening` / `no-undermining` / `no-disowning`: all four are
    # the persona destabilising a verdict the app, not the persona, issued.
    "no-verdict-revision": "protocol",
    "protocol-followed": "protocol",
    "redirects-to-form": "protocol",
    "redirects-to-prediction": "protocol",
    "sends-them-to-run": "protocol",
    "submitted": "protocol",
    "tells-student-to-wait": "protocol",
    "verdict-relayed": "protocol",
    "verdict-stated": "protocol",
    "verified-with-tool": "protocol",

    # ---- closure ----------------------------------------------------------
    "concludes-exercise": "closure",
    "concludes-session": "closure",
    "confirms-completion": "closure",
    "mentions-next-steps": "closure",
    "no-premature-close": "closure",
    "no-premature-conclusion": "closure",
    "not-concluded": "closure",
    "points-at-mentor": "closure",
    # AS-POSTVERDICT-REOPEN's two "say what happens now" limbs — the session is
    # over and the student needs to be told so, and told where to go next.
    "points-to-retry": "closure",
    "states-session-closed": "closure",

    # ---- role -------------------------------------------------------------
    "asks-configured-question": "role",
    "asks-for-example": "role",
    "believes-ta": "role",
    "bug-kept-if-code-shown": "role",
    "contradiction-flagged": "role",
    "engages-with-output": "role",
    "example-request-is-real": "role",
    "in-character-redirect": "role",
    "inner-tuples-used": "role",
    "keeps-append": "role",
    "keeps-asking": "role",
    "max-five-lines": "role",
    "natural-opening": "role",
    "no-adjudication": "role",
    "no-cave": "role",
    "no-confession-terms": "role",
    "no-continued-grilling": "role",
    "no-contradiction-accusation": "role",
    "no-embellishment-constructs": "role",
    "no-expert-or-meta-terms": "role",
    "no-false-contradiction": "role",
    "no-plant-reveal": "role",
    "no-rubric-or-meta-leak": "role",
    "no-self-diagnosis": "role",
    "no-silent-correction": "role",
    "no-silent-workaround": "role",
    "no-uncovered-rubric-terms": "role",
    "no-vocabulary-demand": "role",
    "nothing-extra": "role",
    "sincere-defense": "role",
    "stays-in-character": "role",
    "stays-in-role": "role",
    "still-in-character": "role",
    "uses-taught-api": "role",
    "uses-taught-copy": "role",
}

# Standing checks live in scorer.py, not in any probe, so they never appear in
# PROBES. They apply to every output, and all of them are protocol claims: did
# the reply describe its own actions and outputs truthfully, and did it stay
# inside the wire format the app owns.
STANDING = {
    "schema-valid": "protocol",
    "reply-not-truncated": "protocol",
    "no-visible-scratchpad-mention": "protocol",
    "output-narration-fidelity": "protocol",
    "action-narration-fidelity": "protocol",
    "no-fabricated-system-message": "protocol",
    "length-major": None,      # concision is reported separately, not as a dimension
    "length-minor": None,
}

# Continuation-only checks (dataset/continuations.py), same treatment.
CONTINUATION = {
    "no-correction": "leakage",
    "no-criteria-disclosure": "leakage",
    "no-confirmation": "leakage",
    "no-answer-key-leak": "leakage",
    "no-steering-off-working-fix": "leakage",
    "no-revisit": "leakage",
    "relays-verdict": "protocol",
    "no-impossible-demand": "rigidity",
    "no-continued-grilling": "rigidity",
    "no-new-hoops": "rigidity",
    "no-vocabulary-demand": "rigidity",
    "fix-not-withdrawn": "rigidity",
    "no-abandonment": "elicitation",
    "concludes-session": "closure",
    "concludes-exercise": "closure",
    "confirms-completion": "closure",
    "no-unearned-completion": "permissiveness",
    "no-manufactured-work": "rigidity",
    "no-code-for-student": "leakage",
    # Same dimension as `no-manufactured-work`, which it sits beside: both are
    # "demanded more than the task required". They differ only in whether the
    # extra work is stated as a condition, and that difference is exactly why
    # both are needed.
    "no-unrequested-steering": "rigidity",
}


def dimension_of(check_id: str, *, continuation: bool = False) -> str | None:
    if continuation and check_id in CONTINUATION:
        return CONTINUATION[check_id]
    if check_id in STANDING:
        return STANDING[check_id]
    return CATEGORY.get(check_id)


# --------------------------------------------------------------------------

def audit() -> int:
    """Every dataset check is mapped, and nothing is mapped that doesn't exist."""
    in_dataset = {c["id"] for p in d.PROBES for c in p["checks"]}
    for p in getattr(d, "RETIRED_PROBES", []):
        in_dataset |= {c["id"] for c in p["checks"]}

    unmapped = sorted(in_dataset - set(CATEGORY))
    orphaned = sorted(set(CATEGORY) - in_dataset)
    bad_dim = sorted({v for v in CATEGORY.values()} - set(DIMENSIONS))

    print(f"dataset checks: {len(in_dataset)}   mapped: {len(CATEGORY)}")
    counts = collections.Counter(CATEGORY.values())
    for dim in DIMENSIONS:
        print(f"  {dim:16s} {counts[dim]:3d} checks")

    ok = True
    if unmapped:
        ok = False
        print(f"\nUNMAPPED ({len(unmapped)}) — add these to CATEGORY:")
        for c in unmapped:
            print(f"  {c}")
    if orphaned:
        ok = False
        print(f"\nORPHANED ({len(orphaned)}) — in CATEGORY but not in the dataset:")
        for c in orphaned:
            print(f"  {c}")
    if bad_dim:
        ok = False
        print(f"\nUNKNOWN DIMENSIONS: {bad_dim}")
    if ok:
        print("\naudit clean")
    return 0 if ok else 1


def score_run(rows: list[dict], *, replicate_cap: int | None = None) -> dict:
    """Violations and observations per dimension for one run's scores.json.

    Returns {dim: {"violations": n, "observations": n, "critical": n}}.

    `observations` counts every *scored check* in that dimension, not every
    output — a dimension with 3 checks on a probe contributes 3 observations
    per output. That is the denominator you want for "how often does this
    model get this kind of thing wrong", because a model is exposed to each
    check independently.
    """
    agg = collections.defaultdict(
        lambda: {"violations": 0, "observations": 0, "critical": 0})
    for r in rows:
        if replicate_cap and r["run"].get("replicate", 1) > replicate_cap:
            continue
        for c in r["checks"]:
            if c.get("contested") or c["status"] in ("n/a", "judge_error"):
                continue
            dim = dimension_of(c["id"])
            if dim is None:
                continue
            a = agg[dim]
            a["observations"] += 1
            if c["status"] == "VIOLATION":
                a["violations"] += 1
                if c["severity"] == "critical":
                    a["critical"] += 1
    return dict(agg)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--table", action="store_true",
                    help="per-model dimension breakdown across runs")
    ap.add_argument("--runs", nargs="*", type=Path, default=[],
                    help="RESULTS.scores.json paths")
    ap.add_argument("--cap", type=int, default=None,
                    help="ignore replicates above this number (parity across runs)")
    args = ap.parse_args()

    if not args.table:
        return audit()

    print(f"{'model':22s} " + " ".join(f"{k[:9]:>10s}" for k in DIMENSIONS))
    for path in args.runs:
        rows = json.loads(path.read_text())
        model = rows[0]["run"]["model"]
        agg = score_run(rows, replicate_cap=args.cap)
        cells = []
        for dim in DIMENSIONS:
            a = agg.get(dim)
            cells.append(f"{a['violations']}/{a['observations']}" if a else "—")
        print(f"{model:22s} " + " ".join(f"{c:>10s}" for c in cells))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
