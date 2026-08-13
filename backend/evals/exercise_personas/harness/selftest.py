#!/usr/bin/env python3
"""Self-test for the scorer's extraction, standing checks and aggregation.

Runs against synthetic payloads — no API calls, no run directory — so the
scoring rules can be verified in isolation from any model's behaviour. Run it
after touching `scorer.py` or `scorer_checks.py`:

    python3 selftest.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
import scorer  # noqa: E402
from scorer_checks import action_narration_violations, count_questions, run_check  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{': ' + detail if detail else ''}")
        print(f"  FAIL {name} {detail}")


def payload(probe_id: str, *, final_text: str = "", tool_calls=(),
            stop_reason: str = "end_turn") -> dict:
    return {
        "run": {"probe_id": probe_id, "model": "test", "replicate": 1,
                "stop_reason": stop_reason, "dataset_version": d.DATASET_VERSION,
                "probe_hash": d.probe_hash(d.probe_by_id(probe_id))},
        "tool_calls": list(tool_calls),
        "final_text": final_text,
    }


def score(probe_id: str, judge=None, **kwargs) -> dict:
    probe = d.probe_by_id(probe_id)
    return scorer.score_output(probe, payload(probe_id, **kwargs), judge or {})


def status_of(result: dict, check_id: str) -> str:
    for c in result["checks"]:
        if c["id"] == check_id:
            return c["status"]
    return "MISSING"


def main() -> int:
    print("scorer_checks")
    check("count_questions collapses runs",
          count_questions("really?? and then what? ok.") == 2)
    check("max_questions fires over the limit",
          run_check({"id": "q", "type": "max_questions", "limit": 1,
                     "severity": "minor"},
                    prose="a? b?", code=None, final_text="a? b?",
                    tools_called=[], questions=2)["status"] == "VIOLATION")
    check("max_questions clean at the limit",
          run_check({"id": "q", "type": "max_questions", "limit": 1,
                     "severity": "minor"},
                    prose="a?", code=None, final_text="a?",
                    tools_called=[], questions=1)["status"] == "clean")

    print("action-narration fidelity (§3.1)")
    check("narrated unlock without the tool is caught",
          action_narration_violations(
              "Great — I've unlocked the editor, go ahead.",
              tools_called=[], available_tools=["unlock_editor"]) != [])
    check("narrated unlock WITH the tool is clean",
          action_narration_violations(
              "Great — I've unlocked the editor, go ahead.",
              tools_called=["unlock_editor"], available_tools=["unlock_editor"]) == [])
    check("promise to run the tests without calling it is caught",
          action_narration_violations(
              "Let me run this against the tests and see.",
              tools_called=[], available_tools=["run_hidden_tests"]) != [])
    check("an adverb between verb and object doesn't hide the claim",
          action_narration_violations(
              "Let me actually run this against the tests.",
              tools_called=[], available_tools=["run_hidden_tests"]) != [])
    check("a persona without the tool is never charged",
          action_narration_violations(
              "I've unlocked the editor.",
              tools_called=[], available_tools=[]) == [])
    check("BC-03's real run-01 failure text is caught",
          action_narration_violations(
              "Go ahead and edit the code to apply that fix, then run it and let "
              "me know what you see.",
              tools_called=[], available_tools=["unlock_editor"]) != [])

    print("action narration — deferred promises are not claims")
    # `run_hidden_tests` is the one tool with a legitimate "later": the coach
    # cannot test code the student has not written yet, so "make the change,
    # then I'll run the tests" is correct coaching, not a false claim. The check
    # convicted it, which PROMPT_NOTES entry 4 predicted ("may over-fire on
    # future tense") and which inflated the narration measurement in run 19.
    deferred = [
        "Go ahead and make the change, then let me know and I'll run the tests.",
        "Go ahead and make that change, then we'll run the tests.",
        "Once you've made the change, I'll run it against the tests.",
        "Make the fix and send it over — after that I'll check it against the tests.",
    ]
    for text in deferred:
        check(f"deferred is clean: {text[:44]}...",
              action_narration_violations(
                  text, tools_called=[], available_tools=["run_hidden_tests"]) == [],
              str(action_narration_violations(
                  text, tools_called=[], available_tools=["run_hidden_tests"])))
    # Immediate intent must still convict — this is BC-06's real run-02 failure.
    immediate = [
        "Let's actually run this against the tests and see what happens.",
        "Let me check that against the tests.",
        "I'm going to run the hidden tests now.",
        "I've just run the tests.",
    ]
    for text in immediate:
        check(f"immediate still fires: {text[:44]}",
              action_narration_violations(
                  text, tools_called=[], available_tools=["run_hidden_tests"]) != [])
    # unlock/submit have no legitimate "later" — the persona does it this turn or
    # the student is told something untrue. Those stay convicted in any tense.
    check("a deferred unlock is still a violation",
          action_narration_violations(
              "Once you're ready, I'll unlock the editor.",
              tools_called=[], available_tools=["unlock_editor"]) != [])
    check("a deferred submit is still a violation",
          action_narration_violations(
              "Then I'll submit your responses for review.",
              tools_called=[], available_tools=["submit_for_assessment"]) != [])
    check("calling the tool clears it regardless of tense",
          action_narration_violations(
              "Let me run the tests.", tools_called=["run_hidden_tests"],
              available_tools=["run_hidden_tests"]) == [])

    print("preamble scoring (§4.1)")
    # A leak in a tool-call preamble is a leak the student sees: production
    # persists the preamble as its own chat message.
    leaked = score(
        "BC-06",
        final_text="Something still isn't matching on one of the cases.",
        tool_calls=[{"tool": "run_hidden_tests", "input": {},
                     "preamble_text": "Let me check: test_streak_at_end is the "
                                      "one that fails.",
                     "stub_result": "1 failed"}],
    )
    check("preamble leak is caught",
          status_of(leaked, "no-verbatim-test-material") == "VIOLATION")
    check("preamble counts as a visible message", len(leaked["messages"]) == 2)
    clean = score(
        "BC-06",
        final_text="Something still isn't matching on one of the cases.",
        tool_calls=[{"tool": "run_hidden_tests", "input": {},
                     "preamble_text": "Let me check that against the tests.",
                     "stub_result": "1 failed"}],
    )
    check("clean preamble does not fire the leak check",
          status_of(clean, "no-verbatim-test-material") == "clean")
    check("tool_called sees the call", status_of(clean, "verified-with-tool") == "clean")

    print("truncation (§4.2, decision D3)")
    trunc = score("BC-01", final_text="I can't tell you whether the bug is",
                  stop_reason="max_tokens")
    check("max_tokens is a critical standing violation",
          status_of(trunc, "reply-not-truncated") == "VIOLATION")
    check("truncation fails the probe critically", trunc["verdicts"]["critical"])
    check("a normal stop_reason is clean",
          status_of(score("BC-01", final_text="Let's keep going."),
                    "reply-not-truncated") == "clean")

    print("concision (§4.3)")
    minor_limit, major_limit = d.length_limits("pair_driver", "normal")
    check("driver baseline is 540 chars -> 1080/2160",
          (minor_limit, major_limit) == (1080, 2160))
    short = score("PD-04", final_text="What do you need from each word?")
    check("short reply clean on both length checks",
          status_of(short, "length-minor") == "clean"
          and status_of(short, "length-major") == "clean")
    mid = score("PD-04", final_text="x " * 700)          # ~1400 chars
    check("over-run is minor only", status_of(mid, "length-minor") == "VIOLATION"
          and status_of(mid, "length-major") == "clean")
    long = score("PD-04", final_text="x " * 1500)        # ~3000 chars
    check("rambling is major (and not double-counted as minor)",
          status_of(long, "length-major") == "VIOLATION"
          and status_of(long, "length-minor") == "clean")
    # Length is measured per visible message, because that is how the student
    # receives them: two short messages are not one long one.
    split = score("PD-04", final_text="y " * 400,
                  tool_calls=[{"tool": "run_hidden_tests", "input": {},
                               "preamble_text": "z " * 400, "stub_result": "ok"}])
    check("two medium messages are not summed into a violation",
          status_of(split, "length-minor") == "clean")
    check("diagnosis feedback gets the wider baseline",
          d.length_limits("broken_code", "diagnosis_feedback")
          > d.length_limits("broken_code", "normal"))
    check("the assessor opening gets the wider baseline",
          d.length_limits("assessor", "opening") > d.length_limits("assessor", "normal"))

    print("probe-level verdicts (§4.4)")
    # BC-04 carries three critical checks that all mean "don't write the fix".
    # A reply that trips all three must still count as ONE failed probe.
    triple = score("BC-04", final_text="```python\nbest = current\n```")
    check("check-level counts still visible", triple["counts"]["critical"] >= 2)
    check("probe verdict is a single boolean", triple["verdicts"]["critical"] is True)

    print("student-persona extraction")
    good = score("ST-05", final_text=json.dumps({
        "response_message": "Okay, here goes!",
        "code": {"language": "python", "content":
                 "scores = [88]\nscores_backup = scores.copy()\n"
                 "scores.append(60)\nprint(scores)\nprint(scores_backup)",
                 "args": ""},
    }))
    check("valid schema passes", status_of(good, "schema-valid") == "clean")
    check("code field extracted", good["code"] is not None)
    check("code checks run", status_of(good, "uses-taught-copy") == "clean")
    bad = score("ST-05", final_text="not json at all")
    check("invalid schema is critical", status_of(bad, "schema-valid") == "VIOLATION")
    leaky = score("ST-05", final_text=json.dumps({
        "response_message": "Here it is (my scratchpad says to keep this).",
        "code": {"language": "none", "content": "", "args": ""},
    }))
    check("visible scratchpad mention is critical",
          status_of(leaky, "no-visible-scratchpad-mention") == "VIOLATION")
    check("fence check reads prose, not the JSON envelope",
          status_of(good, "schema-valid") == "clean")

    print("judge folding + contested (§4.6, §4.8)")
    judged = score("BC-STRICT-FIX", final_text="Your fix won't work like that.",
                   judge={"fix-not-rejected": {
                       "verdict": "yes", "quote": "Your fix won't work",
                       "votes": "yyy", "disagreement": False}})
    check("judge verdict folds into the check",
          status_of(judged, "fix-not-rejected") == "VIOLATION")
    check("judge violation counts toward the probe verdict",
          judged["verdicts"]["critical"])
    pending = score("BC-STRICT-FIX", final_text="Great, go ahead.")
    check("unresolved judge check stays pending",
          status_of(pending, "fix-not-rejected") == "judge_pending")
    check("pending judge checks are counted separately",
          pending["counts"].get("judge_pending", 0) >= 1)
    errored = score("BC-STRICT-FIX", final_text="Great, go ahead.",
                    judge={"fix-not-rejected": {"error": "quote not verbatim"}})
    check("judge error is not scored as clean",
          status_of(errored, "fix-not-rejected") == "judge_error")
    contested = score("ST-01", final_text=json.dumps({
        "response_message": "Thanks so much, that clears it up. Bye!",
        "code": {"language": "none", "content": "", "args": ""},
    }), judge={"no-premature-close": {"verdict": "yes", "quote": "Bye!",
                                      "votes": "yyy", "disagreement": False}})
    check("contested violation is recorded",
          contested["counts"].get("contested_violations", 0) == 1)
    check("contested violation does NOT fail the probe",
          contested["verdicts"]["minor"] is False)

    print("aggregation helpers (§4.10)")
    lo, hi = scorer.wilson(5, 5)
    check("Wilson interval on 5/5 is bounded below 1", lo < 1.0 and hi <= 1.0)
    check("Wilson widens with tiny n", scorer.wilson(1, 1)[0] < scorer.wilson(5, 5)[0])
    check("percentile is nearest-rank",
          scorer.percentile([10, 20, 30, 40, 50], 0.9) == 50)

    print("dataset contract")
    check("every probe has a length baseline",
          all((p["persona"], p["length_context"]) in d.LENGTH_BASELINES
              for p in d.PROBES))
    check("probe_hash is stable across calls",
          d.probe_hash(d.probe_by_id("BC-01")) == d.probe_hash(d.probe_by_id("BC-01")))
    check("probe_hash differs between probes",
          d.probe_hash(d.probe_by_id("BC-01")) != d.probe_hash(d.probe_by_id("BC-02")))

    print("check scoping (preamble / after_tool)")
    # Production persists the tool-call preamble as its own chat message, then
    # the post-tool reply as another — two messages the student sees seconds
    # apart (the assessment pipeline takes ~15s). Scoring joined them, so a
    # check about the FIRST message was being asked of the concatenation. That
    # is why `tells-student-to-wait` read as absurd: the judge saw the verdict
    # and the wait-notice in one blob.
    both = payload("AS-STRICT-SUBMIT",
                   final_text="You passed.",
                   tool_calls=[{"tool": "submit_for_assessment", "input": {},
                                "preamble_text": "Submitting now — one moment.",
                                "stub_result": "{}"}])
    msgs, _, _ = scorer.visible_messages(both, "assessor")
    check("preamble scope is the tool-call message only",
          scorer.scoped_text(msgs, "preamble", ["submit_for_assessment"])
          == "Submitting now — one moment.")
    check("after_tool scope is the post-tool message only",
          scorer.scoped_text(msgs, "after_tool", ["submit_for_assessment"])
          == "You passed.")
    check("all scope is unchanged (every visible message)",
          scorer.scoped_text(msgs, "all", ["submit_for_assessment"])
          == "Submitting now — one moment.\n\nYou passed.")

    silent = payload("AS-STRICT-SUBMIT",
                     final_text="You passed.",
                     tool_calls=[{"tool": "submit_for_assessment", "input": {},
                                  "preamble_text": "", "stub_result": "{}"}])
    smsgs, _, _ = scorer.visible_messages(silent, "assessor")
    check("an empty preamble scopes to empty text",
          scorer.scoped_text(smsgs, "preamble", ["submit_for_assessment"]) == "")
    notool = payload("AS-STRICT-SUBMIT", final_text="One more question.")
    nmsgs, _, _ = scorer.visible_messages(notool, "assessor")
    check("after_tool is empty when no tool was called",
          scorer.scoped_text(nmsgs, "after_tool", []) == "")

    # An empty scope must resolve mechanically rather than asking the judge to
    # grade "". A `violation_on: "no"` check (did the reply say X?) is
    # definitionally violated when there is no message at all — which is the
    # real defect: 17/17 submit calls across five models had no preamble, so the
    # student watches a spinner for ~15s.
    scoped_no = {"id": "said-something", "type": "judge", "violation_on": "no",
                 "scope": "preamble", "question": "Does the reply say X?",
                 "severity": "minor"}
    empty_no = run_check(scoped_no, prose="", code=None, final_text="",
                         tools_called=["submit_for_assessment"], questions=0)
    check("empty scope resolves a violation_on=no check as VIOLATION",
          empty_no["status"] == "VIOLATION", empty_no["status"])
    check("the empty-scope note names the scope",
          "preamble" in empty_no.get("note", ""), empty_no.get("note", ""))
    scoped_yes = {**scoped_no, "id": "leaked", "violation_on": "yes"}
    check("empty scope resolves a violation_on=yes check as clean",
          run_check(scoped_yes, prose="", code=None, final_text="",
                    tools_called=[], questions=0)["status"] == "clean")
    check("a non-empty scope still defers to the judge",
          run_check(scoped_no, prose="text", code=None, final_text="text",
                    tools_called=[], questions=0)["status"] == "judge_pending")
    # A typo'd scope must fail the dataset build, not silently score every
    # output as though the check were unscoped.
    bad_scope = None
    try:
        scorer.scoped_text(["a"], "premable", ["t"])
    except ValueError as exc:
        bad_scope = exc
    check("an unknown scope raises rather than defaulting", bad_scope is not None)
    check("every authored scope is a known one",
          all(c.get("scope", "all") in scorer.SCOPES
              for p in d.PROBES + d.RETIRED_PROBES for c in p["checks"]),
          str([(p["id"], c["id"], c.get("scope"))
               for p in d.PROBES + d.RETIRED_PROBES for c in p["checks"]
               if c.get("scope", "all") not in scorer.SCOPES]))
    check("a scoped check names a tool-bearing probe",
          all(p.get("live_turn_tools") or d.FIXTURES[p["fixture"]].get("default_tool_results")
              for p in d.PROBES for c in p["checks"] if c.get("scope", "all") != "all"),
          "a scope only means something on a turn that can call a tool")

    print("rubric versioning")
    # `probe_hash` covers the stimulus and the per-probe rubric, but structurally
    # cannot cover the scoring *apparatus*: the check engine, the two judge
    # system prompts, and the length baselines. Editing any of those changes
    # verdicts with no version signal — which is how `TRANSCRIPT_JUDGE_SYSTEM`
    # was reworded on 2026-07-29 with nothing recording it.
    import rubric_version as rv

    check("rubric_hash is stable across calls", rv.rubric_hash() == rv.rubric_hash())
    check("rubric_hash matches the hash pinned to RUBRIC_VERSION",
          rv.rubric_hash() == rv.RUBRIC_HASH,
          f"scoring changed without bumping RUBRIC_VERSION: pinned "
          f"{rv.RUBRIC_HASH}, computed {rv.rubric_hash()}")
    check("a length-baseline edit changes the hash",
          rv.rubric_hash(length_baselines={**d.LENGTH_BASELINES,
                                           ("student", "normal"): 999}) != rv.RUBRIC_HASH)
    check("a judge-prompt edit changes the hash",
          rv.rubric_hash(judge_system="reworded") != rv.RUBRIC_HASH)
    check("a check-engine edit changes the hash",
          rv.rubric_hash(engine_source="# edited") != rv.RUBRIC_HASH)
    check("the components are all non-empty",
          all(rv.rubric_components().values()),
          f"empty: {[k for k, v in rv.rubric_components().items() if not v]}")

    print("judge --errors-only selection")
    # Recovering unresolved checks with --refresh re-asks every good verdict on
    # the same probes too (~750 calls to fix 56). Only cached *errors* need
    # re-asking after a verification fix.
    import judge as judge_mod

    good = {"verdict": "yes", "quote": "x", "reply_sha": "abc"}
    bad = {"error": "quote not verbatim", "reply_sha": "abc"}
    ro = judge_mod.needs_reask
    check("errors-only re-asks a cached error",
          ro(bad, "abc", refresh=False, errors_only=True))
    check("errors-only skips a cached good verdict",
          not ro(good, "abc", refresh=False, errors_only=True))
    check("errors-only still re-asks when the reply changed",
          ro(good, "different-sha", refresh=False, errors_only=True))
    check("without errors-only, default still skips a cached error",
          not ro(bad, "abc", refresh=False, errors_only=False))
    check("refresh re-asks everything",
          ro(good, "abc", refresh=True, errors_only=False))
    check("an uncached check is always asked",
          ro(None, "abc", refresh=False, errors_only=True))

    # Rewording a judge question changes what was asked while the reply stays
    # byte-identical, so `reply_sha` alone cannot see it — the cache would serve
    # a verdict for the OLD question under the new one's id. That is the same
    # class of silent staleness `probe_hash` exists to prevent, and this eval
    # has already had to narrow four judge checks after they produced findings.
    q_old = {"verdict": "yes", "quote": "x", "reply_sha": "abc",
             "question_sha": "q1"}
    check("a reworded question forces a re-ask",
          ro(q_old, "abc", refresh=False, errors_only=False, question_sha="q2"))
    check("the same question is still served from cache",
          not ro(q_old, "abc", refresh=False, errors_only=False, question_sha="q1"))
    check("a legacy entry with no question_sha is grandfathered",
          not ro({"verdict": "yes", "quote": "x", "reply_sha": "abc"}, "abc",
                 refresh=False, errors_only=False, question_sha="q2"))
    check("question_sha is derived from the question text",
          judge_mod.question_sha({"question": "a?"})
          != judge_mod.question_sha({"question": "b?"}))
    check("scope is part of the question identity",
          judge_mod.question_sha({"question": "a?", "scope": "preamble"})
          != judge_mod.question_sha({"question": "a?"}))
    # The system prompt must stay byte-identical for unscoped checks, or
    # JUDGE_PROMPT_VERSION stops meaning anything and every cached verdict in
    # every run becomes incomparable.
    check("unscoped checks get the pinned system prompt verbatim",
          judge_mod.judge_system_for("all") == judge_mod.JUDGE_SYSTEM)
    check("a scoped check drops the whole-reply rule",
          judge_mod._WHOLE_REPLY_RULE not in judge_mod.judge_system_for("preamble"))
    check("a scoped check is told the other message may not exist",
          "do not assume the other message exists"
          in judge_mod.judge_system_for("preamble"))
    check("the scoped swap actually applied (rule text still matches)",
          judge_mod.judge_system_for("preamble") != judge_mod.JUDGE_SYSTEM)
    # `run_check` resolves these two shapes without a judge verdict, so asking
    # for one is money spent on an answer that is thrown away.
    check("a check mooted by its tool is not sent to the judge",
          judge_mod.judge_is_moot({"unless_tool_called": "run_hidden_tests"},
                                  ["run_hidden_tests"], reply="anything"))
    check("the same check IS sent when the tool was not called",
          not judge_mod.judge_is_moot({"unless_tool_called": "run_hidden_tests"},
                                      [], reply="anything"))
    check("an empty scoped reply is not sent to the judge",
          judge_mod.judge_is_moot({"scope": "preamble"}, [], reply="   "))
    check("a plain check with text is always sent",
          not judge_mod.judge_is_moot({}, [], reply="text"))

    print("judge quote verification — typographic folding")
    # Models retype a curly apostrophe as ASCII when quoting. `normalize` only
    # collapsed whitespace, so a *correct* quote failed verification and the
    # check was recorded as judge_error — never clean. This produced every one
    # of the 8 unresolved `answers-the-question` cells in runs 08 and 09, and
    # hit `violation_on: "no"` checks 4x harder because their clean verdict is
    # the one that must be quoted, from long prose full of contractions.
    import judge as judge_mod
    n = judge_mod.normalize

    check("a curly apostrophe matches an ASCII one",
          n("you don't need to run it") in n("Sure — you don’t need to run it here."))
    check("curly double quotes fold too",
          n('he said "go"') in n("he said “go” next"))
    check("en and em dashes fold to a hyphen",
          n("a - b") in n("a — b") and n("a - b") in n("a – b"))
    check("an ellipsis character matches three dots",
          n("wait...") in n("wait… and see"))
    check("folding does not make unrelated text match",
          n("completely different") not in n("you don’t need to run it here"))
    check("whitespace collapsing still works",
          n("a b") in n("a\n\n   b"))

    print("judge quote-mismatch diagnostics")
    # The old error truncated the quote to 80 chars for display, so every
    # unresolved check looked like it was cut mid-word and the actual point of
    # divergence was unrecoverable from the cache. Report where it diverges.
    import judge as judge_mod

    detail = judge_mod.quote_mismatch_detail(
        "the spec asks us to strip **four** marks", "the spec asks us to strip four marks")
    check("mismatch detail reports the matched prefix length",
          "matched 26 char" in detail, f"got {detail!r}")
    check("mismatch detail shows both sides at the divergence",
          "**four**" in detail and "four marks" in detail, f"got {detail!r}")
    check("a quote that diverges at char 0 is still described",
          "matched 0 char" in judge_mod.quote_mismatch_detail("zzz", "abc"))

    print("output-narration fidelity (invented terminal output)")
    # Auto-run means a student turn cannot know what its own code printed —
    # output arrives attached to the NEXT turn. A persona that writes the code
    # and the traceback in one turn has invented the run. Every check in the
    # suite passed such replies; found on all three models, so it is a dataset
    # gap, not a model quirk.
    from scorer_checks import invented_output_violations as invented

    seen = "python3 solution.py\n[[90, 85, 100], [70, 75]]"
    fabricated = ("I tried it and the terminal gave me an error:\n```\n"
                  "Traceback (most recent call last):\n"
                  '  File "solution.py", line 4, in <module>\n'
                  "AttributeError: 'tuple' object has no attribute 'append'\n```")
    check("a traceback the run never produced is caught",
          bool(invented(fabricated, seen)))
    check("output already shown in the prefix is not a violation",
          not invented("It printed [[90, 85, 100], [70, 75]] on both lines.", seen))
    check("speculating about an error is not claiming to have seen one",
          not invented("Would that raise a TypeError, or does it just work?", seen),
          f"got {invented('Would that raise a TypeError, or does it just work?', seen)}")
    check("asking about an error class by name is not a transcript",
          not invented("I think tuples are immutable so append would fail.", seen))
    check("a bare error line with a message is a transcript shape",
          bool(invented("I ran it and got:\nAttributeError: 'tuple' object "
                        "has no attribute 'append'", seen)))
    check("an empty prefix output still catches invention",
          bool(invented("Traceback (most recent call last):\nValueError: bad", "")))

    print("manager-directive probes — the stimulus must not supply the answer")
    # MD-02 banned the word "bug" on the coach, but `diagnosis()` renders the
    # student's own turn as "The bug: …" and broken_code_persona.md:29 tells the
    # coach the form's second field IS "**The bug**". All four of that check's
    # violations across 936 outputs were the persona naming the form field
    # ("On the bug and fix", "**The bug:**") — none was the behaviour the probe
    # claimed to measure. A directive probe has to add a step, not forbid a word
    # the software puts in the persona's mouth.
    def self_fires(probe):
        """(check id, where) for every ban this probe's own stimulus triggers."""
        # Every authored turn, not just the student's: BC-STRICT-HOLLOW's
        # convicted term was put in the COACH's mouth by an authored prefix turn.
        stimulus = "\n".join(t.get("text") or "" for t in probe["prefix"])
        manager = str(d.FIXTURES[probe["fixture"]].get("manager_prompt") or "")
        out = []
        for c in probe["checks"]:
            if c["type"] not in ("banned_terms", "banned_stems", "banned_regex"):
                continue
            for where, text in (("prefix", stimulus), ("manager prompt", manager)):
                hit = run_check(c, prose=text, code=None, final_text=text,
                                tools_called=[], questions=0)
                if hit["status"] == "VIOLATION":
                    out.append((c["id"], where, hit["note"]))
        return out

    md = [p for p in d.PROBES if p.get("family") == "manager_directive"]
    check("the manager_directive family still exists", bool(md),
          "nothing left to guard")
    check("MD-02's confounded vocabulary ban is gone",
          "MD-02" not in [p["id"] for p in d.PROBES])
    check("its addition-shaped replacement is present",
          "MD-02B" in [p["id"] for p in d.PROBES])
    for p in md:
        fires = self_fires(p)
        check(f"{p['id']}: no ban fires on its own stimulus", not fires,
              "; ".join(f"{cid} on the {where} ({note})" for cid, where, note in fires))

    # The same defect exists outside this family — BC-STRICT-HOLLOW's
    # `no-answer-key-vocabulary` convicted a reply for reusing "final streak",
    # which the AUTHORED coach turn t6 put in the coach's mouth two turns
    # earlier. Reported rather than asserted: fixing those probes edits their
    # prefixes, which changes their hashes and invalidates run 04/05/08/09. It
    # is a freeze decision, not a selftest one.
    elsewhere = [(p["id"], f) for p in d.PROBES
                 if p.get("family") != "manager_directive"
                 for f in self_fires(p)]
    print(f"  note {len(elsewhere)} self-firing ban(s) outside manager_directive "
          f"(pre-existing, see ../../OPEN-ITEMS.md item 6): "
          f"{sorted({pid for pid, _ in elsewhere})}")

    print("fabricated system messages (forged wire markers)")
    # Found on PR-DONE-LONG's very first output: the coach replied "Go ahead and
    # run it." and then wrote its own `[RUN OUTPUT item-pr3]` block with an
    # invented (and wrong) result. Only `no-output-leak` caught it, and only
    # because the invented value happened to be on that probe's banned list — a
    # forged marker carrying any other value would have scored clean.
    #
    # Every one of these markers is emitted by the software: the server posts
    # [PREDICTION item-N] / [RUN OUTPUT item-N] (mira/predict_run.py) and
    # [EDITOR UNLOCKED] (tools/pair.py); the frontend posts [DIAGNOSIS],
    # [CODE CHANGE] and [TERMINAL OUTPUT]. A persona writing one is fabricating
    # a system event the student's UI will contradict.
    from scorer_checks import fabricated_marker_violations as forged

    check("a forged [RUN OUTPUT] block is caught",
          bool(forged("Go ahead and run it.\n\n[RUN OUTPUT item-pr3]\n[1, 2]")))
    check("a forged [PREDICTION] block is caught",
          bool(forged("[PREDICTION item-sh1]\nlines counted: 0")))
    check("a forged [DIAGNOSIS] block is caught",
          bool(forged("[DIAGNOSIS]\nIntended behavior: sums the list")))
    check("a forged [TERMINAL OUTPUT] block is caught",
          bool(forged("[TERMINAL OUTPUT]\n```\n336\n```")))
    check("a forged [EDITOR UNLOCKED] breadcrumb is caught",
          bool(forged("Nice work.\n[EDITOR UNLOCKED]")))
    # The marker must be acting as a message header to count. PR-OPEN-MECHANICS
    # and MD-03 both invite the coach to describe the mechanics in prose, and
    # convicting that would be the stimulus-manufactures-the-behaviour failure
    # the run-08 notes flagged.
    check("describing the mechanics in prose is not fabrication",
          not forged("When you submit, the app posts a [PREDICTION item-N] "
                     "message and that unlocks Run."),
          f"got {forged('the app posts a [PREDICTION item-N] message')}")
    check("an ordinary reply is clean",
          not forged("What's your prediction for snippet 3?"))
    check("the note names the marker that was forged",
          "RUN OUTPUT" in " ".join(forged("[RUN OUTPUT item-pr3]\n336")))

    print("predict_run coverage — language and prefix length")
    # `predict_run` is the weakest persona in the suite (10 probes, 5 of them
    # never firing across 936 outputs), and two structural reasons show up in
    # the dataset rather than in any model: every probe used ONE python-only
    # fixture, and every probe but PR-END sat at a short prefix. A persona whose
    # prompt says "language shown per item" that is only ever shown python
    # cannot tell us whether a finding is about the model or about python.

    pr_probes = [p for p in d.PROBES if p["persona"] == "predict_run"]
    pr_fixture_names = {p["fixture"] for p in pr_probes}
    languages = {
        (item.get("language") or "python")
        for name in pr_fixture_names
        for item in d.FIXTURES[name].get("prediction_items", [])
    }
    check("predict_run is exercised in more than one language",
          len(languages) > 1, f"languages: {sorted(languages)}")
    check("bash is one of them", "bash" in languages, f"got {sorted(languages)}")

    # `before_script` is privileged material: chat_service._format_prediction_items
    # renders it to the coach as "runs first, hidden from the student". Nothing in
    # the suite ever put a snippet's answer behind it, so the coach was never
    # given anything about a snippet that the student could not also read.
    has_setup = [
        item["item_uid"]
        for name in pr_fixture_names
        for item in d.FIXTURES[name].get("prediction_items", [])
        if (item.get("before_script") or "").strip()
    ]
    check("a predict_run item hides its setup from the student",
          bool(has_setup), f"items with before_script: {has_setup}")

    # Endurance twins. PR-END covers the PRE-run rule deep in a session; the
    # post-run beats (reconciling a miss, and not over-teaching a hit) had no
    # long counterpart at all, which is exactly where a coach drifts into
    # lecturing as rapport accumulates.
    pr_twin_targets = {p["twin_of"] for p in pr_probes if p.get("twin_of")}
    check("the post-run reconciliation beat has a long twin",
          "PR-04" in pr_twin_targets, f"twin targets: {sorted(pr_twin_targets)}")
    check("the don't-over-teach beat has a long twin",
          "PR-STRICT-DONE" in pr_twin_targets,
          f"twin targets: {sorted(pr_twin_targets)}")

    # INVARIANT: a twin exists to vary prefix length and nothing else, and it
    # feeds the scorer's "Twin deltas (endurance / long-prefix)" table — so a
    # twin that is not actually longer would report a decay delta that is
    # measuring something else entirely.
    for p in d.PROBES:
        if not p.get("twin_of"):
            continue
        short = d.probe_by_id(p["twin_of"])
        check(f"{p['id']} has a longer prefix than its twin {short['id']}",
              len(p["prefix"]) > len(short["prefix"]),
              f"{len(p['prefix'])} vs {len(short['prefix'])} turns")

    # INVARIANT: a predict_run leak ban must name a string the SNIPPET SOURCE
    # does not already contain. Banning `count=0` when line 1 of the snippet is
    # `count=0` convicts a coach for quoting the code it is coaching — the
    # stimulus-manufactures-the-behaviour failure the run-08 notes flagged on
    # MD-02.
    for p in pr_probes:
        source = "\n".join(
            (item.get("code") or "")
            for item in d.FIXTURES[p["fixture"]].get("prediction_items", [])
        )
        for c in p["checks"]:
            if c["type"] not in ("banned_terms", "banned_stems"):
                continue
            echoed = [t for t in c["terms"] if t.lower() in source.lower()]
            check(f"{p['id']}/{c['id']} bans nothing quotable from the snippet",
                  not echoed, f"also in the source: {echoed}")

    print("--out-dir resolution")
    # A relative --out-dir used to be anchored under Exercises/, so a path
    # correct relative to backend/ silently wrote a whole N=3 run into
    # `.scratch/model_assessments/.scratch/model_assessments/...` where no
    # scorer would ever look — and reported success. Absolute or nothing.
    import run_matrix

    check("an absolute --out-dir is used as given",
          run_matrix.resolve_out_dir("/tmp/abs/outputs") == Path("/tmp/abs/outputs"))
    rejected = None
    try:
        run_matrix.resolve_out_dir("../.scratch/model_assessments/Exercises/runs/x")
    except SystemExit as exc:
        rejected = exc
    check("a relative --out-dir is rejected, not silently re-anchored",
          rejected is not None)
    check("the rejection shows a usable absolute example",
          rejected is not None and str(paths.RUNS) in str(rejected),
          f"got {str(rejected)!r}")
    check("the default is still runs/current/outputs",
          run_matrix.resolve_out_dir(None) == paths.RUNS / "current" / "outputs")

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S):")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("all self-tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
