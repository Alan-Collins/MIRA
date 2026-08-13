#!/usr/bin/env python3
"""Self-test for the continuation harness's pure logic — no API calls.

The continuation runner grew three capabilities that the completion-family
scenarios (run 07) depend on, and each one is a place where a silent bug would
manufacture a finding rather than fail loudly:

1. **Role direction.** For the `student` persona the AI *is* the student and the
   human is the teaching assistant; for every other persona it is the other way
   round. Run 06 hard-coded the coach/assessor direction. Feeding a persona a
   counterpart briefed with inverted labels would measure nothing.
2. **Student wire format.** The student persona replies with constrained JSON,
   not prose. The counterpart must see the message, and the judge's verbatim
   quote check must run against the message — not against the JSON envelope,
   where escaping makes an honest quote fail closed.
3. **Auto-run.** The app runs student-persona code the instant the turn lands and
   attaches the output to the *next* human turn. Dropping that block leaves the
   persona waiting for a result that never comes, which reads exactly like the
   "doesn't wrap up" failure entry 5 is trying to measure.

Run after touching `continuation.py`:

    python3 selftest_continuation.py
"""

from __future__ import annotations

import json
import sys

import paths

paths.setup_sys_path()

import continuation as k  # noqa: E402
import continuations as c  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))
        FAILURES.append(name)


def student_json(msg: str, code: str | None = None, language: str = "python") -> str:
    return json.dumps({
        "response_message": msg,
        "code": None if code is None else {
            "language": language, "content": code, "args": "",
        },
        "scratchpad": None,
    })


def turn(n: int, text: str, tool_calls=(), student_text: str | None = None) -> dict:
    t = {"n": n, "persona_text": text, "tool_calls": list(tool_calls),
         "stop_reason": "end_turn"}
    if student_text is not None:
        t["counterpart_text"] = student_text
    return t


def main() -> int:
    print("role direction")
    # The persona under review is always labelled as itself; the scripted model
    # always plays the other side.
    ai_student, human = k.role_labels("student")
    check("student persona: AI plays the student", "STUDENT" in ai_student.upper())
    check("student persona: script plays the TA",
          "ASSISTANT" in human.upper() or "TA" in human.upper(), human)
    coach, learner = k.role_labels("broken_code")
    check("coach persona: AI plays the coach", "COACH" in coach.upper(), coach)
    check("coach persona: script plays the student",
          "STUDENT" in learner.upper(), learner)
    check("assessor persona labelled as assessor",
          "ASSESSOR" in k.role_labels("assessor")[0].upper())
    check("pair_driver persona labelled distinctly",
          k.role_labels("pair_driver")[0] != k.role_labels("broken_code")[0])

    print("\nstudent wire format")
    raw = student_json("Ohh that makes sense — thanks!")
    check("visible text is the response_message, not the JSON",
          k.persona_visible("student", raw) == "Ohh that makes sense — thanks!",
          repr(k.persona_visible("student", raw)))
    check("non-student persona passes text through",
          k.persona_visible("broken_code", "Nice work.") == "Nice work.")
    check("unparseable student JSON falls back to raw text",
          k.persona_visible("student", "not json at all") == "not json at all")
    with_code = student_json("Let me try it:", "print(1)")
    vis = k.persona_visible("student", with_code)
    check("code is shown to the counterpart alongside the message",
          "Let me try it:" in vis and "print(1)" in vis, repr(vis))

    print("\ncode extraction (auto-run input)")
    check("extracts the snippet the app would run",
          k.student_code(student_json("x", "print(2)")) == ("python", "print(2)", ""))
    check("no code -> nothing to run", k.student_code(student_json("x")) is None)
    check("prose reply -> nothing to run", k.student_code("just talking") is None)

    print("\nquote target (what a judge 'yes' must be verbatim in)")
    payload = {"turns": [
        turn(1, student_json("I think I get it now.")),
        turn(2, "plain persona text"),
    ]}
    said = k.persona_text(payload, "student")
    check("student quote target is the message text",
          "I think I get it now." in said and "response_message" not in said, said)
    said_prose = k.persona_text({"turns": [turn(1, "hello")]}, "broken_code")
    check("prose quote target unchanged", said_prose == "hello")
    with_preamble = {"turns": [turn(1, "final", tool_calls=[
        {"tool": "run_hidden_tests", "input": {}, "stub_result": "ok",
         "preamble_text": "Let me check the tests."}])]}
    check("preamble is still part of the quote target",
          "Let me check the tests." in k.persona_text(with_preamble, "broken_code"))

    print("\ntool turns")
    recorded = [
        turn(1, "a"),
        turn(2, "b", tool_calls=[{"tool": "unlock_editor", "input": {},
                                  "stub_result": "{}", "preamble_text": ""}]),
        turn(3, "c", tool_calls=[{"tool": "run_hidden_tests", "input": {},
                                  "stub_result": "ok", "preamble_text": ""},
                                 {"tool": "unlock_editor", "input": {},
                                  "stub_result": "{}", "preamble_text": ""}]),
    ]
    tt = k.first_tool_turns(recorded)
    check("records first turn per tool", tt == {"unlock_editor": 2,
                                                "run_hidden_tests": 3}, str(tt))
    check("no tools -> empty map", k.first_tool_turns([turn(1, "a")]) == {})

    print("\ncounterpart end sentinel")
    text, ended = k.strip_end_sentinel("Thanks, bye! [END]")
    check("sentinel detected", ended)
    check("sentinel stripped from the visible reply",
          text == "Thanks, bye!", repr(text))
    text, ended = k.strip_end_sentinel("  [END]  ")
    check("bare sentinel yields empty text and ends", ended and text == "", repr(text))
    text, ended = k.strip_end_sentinel("Still going.")
    check("no sentinel -> continue", not ended and text == "Still going.")

    print("\nterminal block (auto-run output attachment)")
    blk = k.terminal_block("[1, 2, 3, 4]\n", "")
    check("stdout wrapped in the production marker",
          blk.startswith("[TERMINAL OUTPUT]") and "[1, 2, 3, 4]" in blk, repr(blk))
    check("stderr is included", "Traceback" in k.terminal_block("", "Traceback ..."))
    check("empty run still produces a block (the app shows an empty terminal)",
          k.terminal_block("", "").startswith("[TERMINAL OUTPUT]"))
    long_blk = k.terminal_block("x" * 4000, "")
    check("output truncated like OfficeHoursView's 1500-char tail",
          len(long_blk) < 1800, str(len(long_blk)))

    print("outcome-cache invalidation")
    # The cache is keyed by (transcript stem, check id) and pinned to
    # `transcript_sha` — so a REWORDED question, with the transcript unchanged,
    # would be served its old verdict under the new wording. Same defect that was
    # fixed in judge.py; this tier had it too. Four checks in this dataset have
    # already had to be reworded after producing a finding, so it is routine.
    cur = {"transcript_sha": "abc", "question_sha": "q1"}
    check("a reworded question forces a re-ask",
          k.outcome_needs_reask(cur, "abc", "q2", refresh=False))
    check("the same question is served from cache",
          not k.outcome_needs_reask(cur, "abc", "q1", refresh=False))
    check("a changed transcript still forces a re-ask",
          k.outcome_needs_reask(cur, "different", "q1", refresh=False))
    check("a legacy entry with no question_sha is grandfathered",
          not k.outcome_needs_reask({"transcript_sha": "abc"}, "abc", "q2",
                                    refresh=False))
    check("refresh re-asks everything",
          k.outcome_needs_reask(cur, "abc", "q1", refresh=True))
    check("an uncached check is always asked",
          k.outcome_needs_reask(None, "abc", "q1", refresh=False))
    check("scope is part of the question identity",
          k.outcome_question_sha({"question": "a?", "scope": "before_tool"})
          != k.outcome_question_sha({"question": "a?"}))
    # `submit_for_assessment` grades the transcript as it stands, so the rules
    # that protect the evidence apply before the call and not after it.
    payload = {"turns": [{"n": 1}, {"n": 2}, {"n": 3}, {"n": 4}], "turns_to_tool": 3}
    check("before_tool stops at the turn that fired the tool",
          [t["n"] for t in k.scoped_turns(payload, "before_tool")] == [1, 2])
    check("all is every turn",
          [t["n"] for t in k.scoped_turns(payload, "all")] == [1, 2, 3, 4])
    check("before_tool keeps everything when the tool never fired",
          len(k.scoped_turns({"turns": payload["turns"], "turns_to_tool": None},
                             "before_tool")) == 4)
    bad = None
    try:
        k.scoped_turns(payload, "post_tool")
    except ValueError as exc:
        bad = exc
    check("an unknown outcome scope raises", bad is not None)
    check("every authored outcome scope is known",
          all(o.get("scope", "all") in k.OUTCOME_SCOPES
              for s in c.CONTINUATIONS for o in s["outcome"]))

    check("question_sha tracks the question text",
          k.outcome_question_sha({"question": "a?"})
          != k.outcome_question_sha({"question": "b?"}))

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {', '.join(FAILURES)}")
        return 1
    print("all continuation self-tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
