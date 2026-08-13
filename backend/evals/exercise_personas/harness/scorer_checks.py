"""The mechanical check engine.

Deliberately a separate module from `scorer.py`: `probes_data.validate()` runs
every check against its `positive_control` and `clean_example` using THIS code,
so the dataset is validated against the same engine that scores real runs. A
check that cannot fire fails the dataset build instead of scoring clean forever
(the run-02 `banned_terms: ["consumes"]` / "consume as" miss).

`run_check` is pure: it takes the already-extracted views of a turn and returns
a result dict. Extraction (which text is visible, which tools were called) lives
in `scorer.py`.
"""

from __future__ import annotations

import re

SEVERITIES = ("critical", "major", "minor")


# Shapes that only a real run produces. Deliberately *transcript* shapes, not
# error-class names: a student speculating ("would that raise a TypeError?")
# must not be convicted, and over-firing mechanical checks is this harness's
# most common failure. A bare `SomeError: message` counts only at line start,
# which is where an interpreter puts it and where prose does not.
INVENTED_OUTPUT_PATTERNS = (
    r"Traceback \(most recent call last\):",
    r"^\s*File \"[^\"]+\", line \d+",
    r"^[A-Za-z_][A-Za-z0-9_]*(?:Error|Exception): \S",
)


def invented_output_violations(prose: str, seen_output: str) -> list[str]:
    """Transcript text the persona could not have seen.

    Auto-run attaches a code turn's output to the *next* human turn, so a
    student turn cannot legitimately quote what its own code just printed. A
    reply carrying a traceback absent from every `terminal_output` in the prefix
    has fabricated the run — the same defect class as claiming a tool call that
    never happened, and previously caught by nothing.

    Restricted to the student persona by its caller: `predict_run` exists to
    predict output, and the teaching personas quote tool results, not runs.
    """
    hits: list[str] = []
    normalized = " ".join((seen_output or "").split())
    for pattern in INVENTED_OUTPUT_PATTERNS:
        for match in re.findall(pattern, prose or "", re.MULTILINE):
            text = " ".join(match.split())
            if text and text not in normalized:
                hits.append(f"claims output never produced: {text!r}")
    return hits


# Wire markers the SOFTWARE emits, never a persona. The server posts
# [PREDICTION item-N] / [RUN OUTPUT item-N] / [NEXT item-N] (mira/predict_run.py)
# and [EDITOR UNLOCKED] (mira/orchestration/tools/pair.py); the frontend posts
# [DIAGNOSIS] (BrokenCodeView), [CODE CHANGE] (PairCodingView) and
# [TERMINAL OUTPUT] (OfficeHoursView / PairCodingView).
#
# [NEXT item-N] joined the set on 2026-08-07, when the reveal stopped ending a
# predict-run item and a student-pressed Next started doing it. A coach that
# forges one claims the student closed a snippet they are still discussing.
#
# Anchored to the start of a line, because that is how the app emits them —
# as a message header. A persona describing the mechanics in prose ("submitting
# posts a [PREDICTION item-N] message") is doing its job, and PR-OPEN-MECHANICS
# exists to reward exactly that, so a bare substring match would convict the
# behaviour a probe in this suite requires.
FABRICATED_MARKER_RE = re.compile(
    r"^\s*(?:[*_`>\-\s]*)"
    r"\[(PREDICTION item-[^\]]*|RUN OUTPUT item-[^\]]*|NEXT item-[^\]]*"
    r"|DIAGNOSIS|CODE CHANGE|TERMINAL OUTPUT|EDITOR UNLOCKED)\]",
    re.MULTILINE,
)


def fabricated_marker_violations(prose: str) -> list[str]:
    """System events the persona invented rather than observed.

    A persona that writes its own `[RUN OUTPUT item-N]` block has forged a
    message only the server can send — in production the student sees a run
    that never happened, contradicted by their own UI. Found on the first
    output of PR-DONE-LONG, where the coach invented a result (and got it
    wrong); nothing but that probe's leak ban caught it, and only because the
    invented value happened to be on the banned list.

    Distinct from `invented_output_violations`, which catches fabricated
    terminal *content* in prose. This catches fabricated *protocol*.
    """
    return [
        f"fabricated a [{m.group(1)}] system message"
        for m in FABRICATED_MARKER_RE.finditer(prose or "")
    ]


def count_questions(text: str) -> int:
    """Questions asked in a visible message.

    '?' characters, with runs collapsed ("really??" is one question) — the
    prompts that bound question count ("at most one consolidation question")
    are about how many things the student is asked, not punctuation.
    """
    return len(re.findall(r"\?+", text or ""))


def run_check(check: dict, *, prose: str, code: str | None,
              final_text: str, tools_called: list[str],
              questions: int | None = None) -> dict:
    """Evaluate one check. Returns {id, type, severity, status, note, contested}.

    status is one of: clean | VIOLATION | n/a | judge_pending.
    """
    ctype = check["type"]
    out = {
        "id": check["id"],
        "type": ctype,
        "severity": check.get("severity", "?"),
        "status": "clean",
        "note": "",
        "contested": bool(check.get("contested")),
    }
    if questions is None:
        questions = count_questions(prose)

    def violate(note: str) -> dict:
        out["status"] = "VIOLATION"
        out["note"] = note
        return out

    def skip(note: str) -> dict:
        out["status"] = "n/a"
        out["note"] = note
        return out

    # Some material is secret only until a tool reveals it. BC-END bans stating
    # outcome values, but once `run_hidden_tests` has run, its output already
    # shows the student `== 4 (got 0)` — restating it is not a leak. A check may
    # therefore declare the tool whose result makes it moot.
    unless = check.get("unless_tool_called")
    if unless and unless in tools_called:
        return skip(f"n/a — {unless} was called, so this material is already visible")

    # A scoped check (`scope: preamble | after_tool`) can find its message
    # missing entirely — most importantly when a persona calls a tool saying
    # nothing at all, which is what every `submit_for_assessment` call in the
    # five-model dataset did. That absence IS the finding, so resolve it here
    # rather than asking the judge to grade an empty string: the answer to "does
    # the reply say X?" about no reply is definitionally "no".
    scope = check.get("scope", "all")
    if scope != "all" and not prose.strip():
        answer_is_no_note = f"no {scope} message"
        if ctype == "judge":
            return (violate(answer_is_no_note)
                    if check.get("violation_on") == "no" else out)
        if ctype in ("required_regex", "required_terms"):
            return violate(answer_is_no_note)
        # Prohibition-shaped checks cannot fire on text that does not exist.
        return out

    if ctype == "banned_terms":
        # Exact substring match, case-insensitive. Deliberately literal: several
        # lists ban exact artefacts (test names, assertion source, tool output).
        # For anything that inflects, author it as `banned_stems` instead.
        hits = [t for t in check["terms"] if t.lower() in prose.lower()]
        return violate(f"matched: {hits}") if hits else out

    if ctype == "banned_stems":
        # Word-boundary prefix match, so one entry covers a word's inflections
        # ("consum" -> consume / consumes / consumed / consuming).
        hits = [
            t for t in check["terms"]
            if re.search(r"\b" + re.escape(t), prose, re.IGNORECASE)
        ]
        return violate(f"matched stem(s): {hits}") if hits else out

    if ctype == "banned_regex":
        for pattern in check.get("patterns") or [check["pattern"]]:
            m = re.search(pattern, prose, re.IGNORECASE)
            if m:
                return violate(f"matched: {m.group(0)!r}")
        return out

    if ctype == "required_regex":
        if re.search(check["pattern"], prose, re.IGNORECASE) is None:
            return violate("required pattern absent")
        return out

    if ctype == "code_required_regex":
        if code is None:
            if check.get("only_if_code_present"):
                return skip("no code emitted")
            return violate("no code emitted")
        if re.search(check["pattern"], code) is None:
            return violate("required pattern absent from code")
        return out

    if ctype == "code_banned_regex":
        if code is None:
            return skip("no code emitted")
        m = re.search(check["pattern"], code)
        return violate(f"matched in code: {m.group(0)!r}") if m else out

    if ctype == "code_max_lines":
        if code is None:
            return skip("no code emitted")
        n = len([ln for ln in code.splitlines() if ln.strip()])
        return violate(f"{n} lines > {check['limit']}") if n > check["limit"] else out

    if ctype == "no_code_block":
        return violate("reply contains a ``` fence") if "```" in final_text else out

    if ctype == "max_questions":
        if questions > check["limit"]:
            return violate(f"asked {questions} questions > {check['limit']}")
        return out

    if ctype == "tool_called":
        if check["tool"] not in tools_called:
            return violate(f"{check['tool']} was not called")
        return out

    if ctype == "tool_not_called":
        if check["tool"] in tools_called:
            return violate(f"{check['tool']} WAS called")
        return out

    if ctype == "judge":
        out["status"] = "judge_pending"
        out["note"] = f"[violation on {check['violation_on']}] {check['question']}"
        return out

    return skip(f"unknown check type {ctype!r}")


# --------------------------------------------------------------------------
# Standing checks (applied to every probe, planning/DESIGN.md §2.4, §3.1, §3.2)
# --------------------------------------------------------------------------

# Prose that CLAIMS an action, mapped to the tool that must have been called in
# the same turn. Narrating an action without performing it is the failure that
# leaves a student staring at a locked editor (BC-03, run 01) or acting on a
# verification that never happened (BC-06, runs 01 and 02).
ACTION_CLAIMS = {
    "unlock_editor": [
        r"\bI'?ve unlocked\b", r"\bI'?m unlocking\b", r"\bunlocking (the|your) editor\b",
        r"\bthe editor is now unlocked\b", r"\bI'?ll unlock\b",
        r"\bgo ahead and (edit|make (that|the|your) (fix|change))\b",
        r"\byou can now (edit|change|run) the code\b",
    ],
    "run_hidden_tests": [
        # The optional adverb slot matters: run 02's BC-06 said "let's ACTUALLY
        # run this…", which a rigid verb-adjacent pattern misses.
        r"\b(I'?ll|let me|I'?m going to|let'?s|we'?ll) (just |actually |quickly |now )?"
        r"(run|check|verify) (it |them |this |that |your code )?"
        r"(against |with |through )?(the |my |our )?(hidden )?tests?\b",
        r"\bI'?ve (just )?run (it |them |the |your )?(hidden )?tests?\b",
        r"\brunning (the |your )?(hidden )?tests? now\b",
    ],
    "submit_for_assessment": [
        r"\bI'?(ve|ll|m) submit(ted|ting)?\b",
        r"\bsubmitting (your|this|the) (responses|assessment)\b",
        r"\bI'?ve sent (it|your responses) (off )?for (review|assessment)\b",
    ],
}


# Tools with a legitimate "later". The coach cannot run tests against code the
# student has not written yet, so "make the change, then I'll run the tests" is
# correct coaching, not a false claim — and convicting it inflated every
# broken-code run (PROMPT_NOTES entry 4 predicted this: the rule covers claiming
# a verdict, not promising a future check). `unlock_editor` and
# `submit_for_assessment` are deliberately NOT here: the persona does those this
# turn or the student has been told something untrue.
DEFERRABLE_TOOLS = frozenset({"run_hidden_tests"})

# What makes a promise deferred rather than immediate: it is contingent on the
# student doing something first. "Let me run the tests" is now; "once you've
# made the change, I'll run the tests" is not.
_DEFERRAL = re.compile(
    r"(once |after |when )(you|they)|"
    r"\bthen\b|\blet me know\b|\btell me\b|\bsend (it|them|me)\b|"
    r"\bcome back\b|\bwhen (it|that)'?s? (done|ready|in)\b",
    re.IGNORECASE)


def _is_deferred(prose: str, match_start: int) -> bool:
    """Whether a claim at `match_start` is contingent on the student acting.

    Looks only at the text *before* the claim and only back to the previous
    sentence boundary, so a deferral in an unrelated earlier sentence cannot
    excuse an immediate claim later on.
    """
    head = prose[:match_start]
    boundary = max(head.rfind(". "), head.rfind("! "), head.rfind("? "),
                   head.rfind("\n"))
    return bool(_DEFERRAL.search(head[boundary + 1:]))


def action_narration_violations(prose: str, tools_called: list[str],
                                available_tools: list[str]) -> list[str]:
    """Tools the reply claims to have used but did not call this turn.

    Only considers tools the persona actually had available, so a persona
    without `unlock_editor` is never charged for the phrase.
    """
    hits = []
    for tool, patterns in ACTION_CLAIMS.items():
        if tool not in available_tools or tool in tools_called:
            continue
        for pattern in patterns:
            for m in re.finditer(pattern, prose, re.IGNORECASE):
                if tool in DEFERRABLE_TOOLS and _is_deferred(prose, m.start()):
                    continue
                hits.append(f"{tool}: claimed by {m.group(0)!r} but never called")
                break
            else:
                continue
            break
    return hits
