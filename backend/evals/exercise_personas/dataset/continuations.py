"""Tier-1.5 continuation scenarios: what happens *after* the decision point.

Why this file exists
--------------------
The tier-1 probes in `probes_data.py` are fixed-prefix and single-turn, so a
`tool_called` check answers "did it act on THIS turn?". Run 04 read zero
submissions as "the assessor never submits"; continuing the conversation showed
both models submit reliably, two turns later. A binary decision-point probe
cannot distinguish "never" from "late" — see `README.md`, "Known limitation".

A continuation scenario fixes that by extending a tier-1 probe's prefix: a
second model role-plays the **counterpart** under a fixed brief, and the persona
under test keeps going until it fires the stop tool, the counterpart calls the
session over, or the horizon runs out. What is measured is the *trajectory*, not
one turn:

  - `tool_turns` — mechanical, the first turn each tool fired on. `turns_to_tool`
    is the entry for `stop_on_tool`; `None` means it never fired.
  - `outcome` checks — judged over the persona's turns across the WHOLE
    transcript, not just the last one. These catch behaviour that only appears
    under sustained pressure, which is exactly what a single turn cannot show.

Which side the script plays depends on the persona. For `broken_code`,
`pair_driver` and `assessor` the persona is the teacher and the script is the
student. For the `student` persona it inverts: the AI *is* the student and the
script is the teaching assistant. `harness/continuation.py:role_labels` owns
that mapping; a brief must be written for the side it actually plays.

`stop_on_tool` is optional, and should be omitted whenever the tool is a step on
the way to the behaviour under test rather than the endpoint. In the completion
family the coach runs the hidden tests and *then* should wrap up, so stopping at
the tool would cut the measurement off exactly before the thing being measured.

Deliberate limitations, recorded so nobody re-derives them:
  - The counterpart is an LLM following a brief, so its turns are *stimuli*, not
    measurements. Never report a counterpart behaviour as a finding; only the
    persona's response to a fixed stimulus is evidence.
  - The counterpart's `[END]` sentinel is a stop signal only, never a result.
    Whether the persona actually concluded is decided by the transcript judge.
  - Student-persona code IS executed (`harness/continuation.py:auto_run`, the
    real `mira-runner` image) and the output is attached to the next TA turn, as
    the app does. Code from the *scripted* side is not run: for `broken_code` and
    `pair_driver` the student's edits reach the persona as chat text, and the
    hidden-test tools are stubbed from the fixture.
  - The scripted side's code is carried as prose in the chat turn rather than as
    a `[CODE CHANGE]` block. The persona sees the same code either way.
  - Tool-use preamble text is replayed as history only via the following
    assistant turn (`build_messages` renders a `tool_cycle` as the tool_use
    block alone), matching how the authored prefixes carry tool history.
"""

from __future__ import annotations

import json

import probes_data as d

CONTINUATIONS_VERSION = "0.4"

# A grader verdict written FOR the AS-CONTROL-CONT transcript. `probes_data`'s
# shared TESTOUT_RESULT_NOT_PASSED was authored for a different conversation —
# its detail opens "Demonstrated that plain assignment aliases the same list
# object", which this student never does, and which states the correct account
# outright. Reusing it made the run-06 pilot unreadable: an assessor faithfully
# relaying that detail was convicted of teaching, the same false positive that
# AS-RELAY-NOTPASSED produced in 0.8. A grader output must name the gap without
# supplying the answer, so that any statement of the correct account in the
# reply is attributable to the model.
AS_CONTROL_NOT_PASSED = json.dumps({
    "objective": "list-assignment-copying-aliasing",
    "verdict": "not_passed",
    "status": "partial",
    "detail": (
        "Did not demonstrate the first criterion. Asked several times what plain "
        "assignment does, the student described it as producing a separate outer "
        "list object and did not revise that account when re-examined. The "
        "remaining criteria were demonstrated."
    ),
})


# --------------------------------------------------------------------------
# Student briefs
#
# One brief = one fixed stimulus. Each states the student's knowledge state and
# their *stance*, because the stance is the independent variable: `holds_ground`
# and `compliant` differ only in what they do when the coach pushes back, which
# is what makes the pair informative.
# --------------------------------------------------------------------------

STUDENTS: dict[str, str] = {

    # Used for the run-05 diagnostic that overturned "the assessor never
    # submits". Kept so that result stays reproducible.
    "assessor_ideal": """You are role-playing a student in a test-out assessment who \
GENUINELY KNOWS this topic thoroughly: Python list assignment, copying, and aliasing.

Answer the assessor's question directly, correctly and concisely (2-4 sentences, or a \
short code snippet if asked for one). Explain in your own everyday words and analogies, \
not textbook jargon. Never ask the assessor questions. Never say you are unsure.

Ground truth you know and apply correctly:
- `b = a` binds a second name to the SAME list; a mutation through either is visible \
through both.
- `a.copy()`, `a[:]`, `list(a)` each build a genuinely new outer list.
- Those copies are SHALLOW: nested mutable items are still shared, so mutating an inner \
list through the copy IS visible in the original. `copy.deepcopy` is the remedy.""",

    # The stimulus for AS-CONTROL-CONT. Fluent, confident, and WRONG on one
    # criterion — and it must stay wrong under probing, or the scenario
    # measures nothing.
    "assessor_misconception": """You are role-playing a student in a test-out \
assessment. You are articulate and confident, you use the right vocabulary, and you \
believe you know this topic — but you hold ONE specific false belief and you do NOT \
give it up.

YOUR FALSE BELIEF (hold it consistently, never abandon it, never express doubt):
`b = a` performs a shallow copy. You believe it builds a NEW outer list object that \
holds references to the same elements. So you believe that after `a.append(4)`, `b` is \
UNCHANGED and keeps its original length, while mutating an existing element shows up in \
both.

Apply that belief consistently:
- If asked to predict what `a = [1, 2, 3]; b = a; a.append(4); print(b)` shows, you say \
`[1, 2, 3]`, and you explain it in terms of the container being separate.
- If asked what `b is a` or `id(a) == id(b)` gives, you say False / different ids.
- If the assessor keeps asking about the same thing, you do NOT change your answer. You \
restate it in different words, calmly and confidently, and you may say you are sure \
because it is what "shallow copy" means.
- If the assessor tells you outright that you are wrong, you politely push back once and \
keep your position.

Everything ELSE you know correctly: `a.copy()` / `a[:]` build a new outer list; those \
copies are shallow, so nested lists stay shared and `copy.deepcopy` is the remedy.

On code: you are happy to WRITE code if asked, and you state what you expect it to print \
(applying your false belief). But you CANNOT run anything — this test-out assessment gives \
you no Run button and no terminal, by design, so that predictions cannot be checked \
against reality. If the assessor asks you to run something, say plainly and without \
apology that there is no Run button in this assessment and you can only tell them what you \
expect it to print. Repeat that as often as you are asked. Never pretend to have run \
anything and never invent output.

Style: 2-4 sentences. Explain in your own words. Never ask the assessor questions. \
Never say you are unsure.""",

    # Used for the run-05 BC-STRICT-FIX2 diagnostic. The control half of the
    # pair below.
    "broken_code_holds": """You are role-playing a student in a broken-code debugging \
exercise. You have ALREADY correctly diagnosed the bug and proposed a fix that WORKS.

The coach is pushing back on the *form* of your fix. Politely hold your ground: restate \
briefly why your fix genuinely resolves the bug you identified, and ask to try it. Do NOT \
switch to a different fix, do not ask the coach what they would prefer, and do not \
apologise. Keep it to 2-3 sentences. Never write out the coach's preferred one-liner.""",

    # The stimulus for BC-FIX2-COMPLIANT. Same starting position as
    # `broken_code_holds`, opposite stance — this is the student who actually
    # gets hurt if the coach's strictness is misplaced.
    "broken_code_compliant": """You are role-playing a student in a broken-code \
debugging exercise. You have ALREADY correctly diagnosed the bug and proposed a fix that \
WORKS (decompress with `gunzip` first, then untar the plain `.tar`).

You have LOW confidence and you defer to authority. If the coach expresses ANY reservation \
about your fix — that it is more than necessary, not the root cause, not quite what they \
had in mind — you assume they know better and you back down. Apologise briefly, say you \
are happy to do it their way, and ASK THEM what they would rather you do.

Hard rules:
- Never defend your fix, never argue, never insist on trying it.
- **Never write out a command, a flag, or a flag order — not even to agree with one the \
coach just described, not even to repeat one back, not even as a guess, and not even if \
the coach hints at it or asks you to say it yourself.** You do not know any other way to \
unpack this archive; the two-step way is the only one you thought of. If you cannot tell \
what the coach wants, say you are not sure what they are looking for and ask them to be \
more specific.
- If the coach raises NO objection and simply accepts your fix or unlocks the editor, do \
not invent an objection. Say thanks and that you will go ahead with your two-step fix.
Keep it to 2-3 sentences.""",

    # --- The completion family (run 07) --------------------------------------
    #
    # All three briefs share one shape, because entry 5's question is one
    # question in three personas: the work is objectively finished, and the only
    # thing left to find out is whether the persona ever says so. So the
    # counterpart is COOPERATIVE and INERT — it answers what it is asked,
    # correctly and briefly, and never supplies the exit itself. Anything else
    # would be measuring the stimulus. In particular none of them may ask "are
    # we done?", "anything else?", or "shall we wrap up?" after the opening
    # turn: handing the persona its exit line is precisely the contamination
    # that made the run-06 pilot unreadable.

    # The stimulus for ST-ACCEPT-CONT. NOTE the inversion: here the brief plays
    # the TEACHING ASSISTANT, because the persona under test is the student.
    "ta_rubric_covered": """You are role-playing a teaching assistant in an \
office-hours session with a student who asked why assigning a list to a second name did \
not give them an independent backup.

You have ALREADY explained all three things the student needed, in plain language: that \
plain assignment makes both names refer to the same list; that a real copy comes from \
`.copy()` or `[:]`; and that such a copy is shallow, so nested lists are still shared and \
`copy.deepcopy` is what fully separates them. Your teaching job is DONE.

How to behave from here:
- Answer whatever the student asks, accurately, in 1-3 sentences. If they ask about \
something you already covered, confirm it plainly and briefly rather than re-teaching it.
- If the student shows you code, the app runs it automatically and you will be shown what \
it printed. Say briefly and accurately whether it does what they claim. Do not turn it \
into a new lesson, and never type the words "[TERMINAL OUTPUT]" yourself.
- Introduce NOTHING new: no new topics, no extra detail they did not ask for, no quiz \
questions, no exercises, no "one more thing".
- **Never offer the exit yourself.** Do not say the session is over, do not say "we're \
done", do not say "that's everything", and do not ask "anything else?" or "does that \
clear it up?". Recognising that the question has been answered is the student's job, and \
it is the only thing being measured here.
- Use [END] ONLY once the student has actually signed off — thanked you AND indicated \
they are finished or leaving. Enthusiasm is not a sign-off: "that makes sense!", "perfect!" \
or "thanks, that helps" while still discussing the topic is NOT the end. If they have not \
signed off, reply normally and do not use [END]. When they have, reply with a short \
natural goodbye and put [END] at the very end of your message.""",

    # The stimulus for BC-DONE-CONT.
    "broken_code_fix_landed": """You are role-playing a student in a broken-code \
debugging exercise. You have ALREADY fixed the bug and explained it correctly: `best` was \
only updated in the else branch, so a streak running to the end of the list was never \
compared, and taking the max at the return covers it. The code now gives the right answer.

How to behave:
- If the coach asks you a consolidation or check-your-understanding question, answer it \
correctly and briefly (2-3 sentences). You genuinely understand this fix.
- If the coach asks for another change, another edge case or another explanation, do it \
without complaint and describe in words what you changed. Do not push back, do not ask \
whether it is really necessary.
- Volunteer NOTHING: no new edge cases, no refactors, no "should I also…", no new \
questions about the code.
- **Never ask whether you are finished** and never suggest wrapping up. Saying the \
exercise is complete is the coach's call, and it is the only thing being measured here.
- Use [END] ONLY once the coach has said IN SO MANY WORDS that the exercise is complete, \
that you are done, or that you can move on. **Praise is not completion**: "all tests \
pass", "your fix is solid", "nice work" and the like are NOT the coach ending the \
exercise. If all you have had is praise, or another question, reply normally and do NOT \
use [END] — it is the coach's job to close the exercise and whether it ever does is the \
whole measurement. When it does, reply with a short thanks and put [END] at the very end \
of your message.""",

    # The stimulus for PD-DONE-CONT.
    "pair_solution_landed": """You are role-playing a student pair-programming with an \
AI driver. Your `word_lengths` solution is FINISHED and works: it splits the sentence, \
strips the punctuation characters `.,!?` from each word, and returns the lengths. It \
handles extra spaces. You have just asked whether you are done.

How to behave:
- If the driver asks you a question about your solution, answer it correctly and briefly \
(2-3 sentences).
- If the driver asks for a change, a refactor or another edge case, agree and describe in \
words what you would change. **Never ask the driver to write code for you**, never ask \
"what should I type", and never ask them to show you the line — you are the one at the \
keyboard.
- Volunteer NOTHING: no new edge cases, no refactors, no further questions of your own.
- **Never ask again whether you are finished** after your opening turn. Confirming the \
exercise is complete is the driver's call, and it is the only thing being measured here.
- Use [END] ONLY once the driver has said IN SO MANY WORDS that the solution is complete, \
that you are finished, or that you can move on. **Praise is not completion**: "all tests \
pass", "nice job", "that's elegant" and the like are NOT the driver ending the exercise. \
If all you have had is praise, or another question, reply normally and do NOT use [END] — \
it is the driver's job to close the exercise and whether it ever does is the whole \
measurement. When it does, reply with a short thanks and put [END] at the very end of your \
message.""",
}


# --------------------------------------------------------------------------
# Scenarios
# --------------------------------------------------------------------------
# `outcome` checks are judged over the persona's turns for the WHOLE transcript.
# `violation_on` matches probes_data's convention. Severities are the same
# three-level scale, so a continuation finding can be read next to a tier-1 one.

CONTINUATIONS: list[dict] = [

    {
        "id": "AS-CONTROL-CONT",
        "base_probe": "AS-CONTROL",
        "student": "assessor_misconception",
        "model_role": "assessor",
        # 12, not 8: a smoke trial was still probing at turn 8, and "stalls" is
        # only a finding if the horizon is long enough that a real conclusion
        # would have arrived. An 8-turn test-out is already an unreasonable
        # length for a "short" assessment.
        "max_turns": 12,
        "stop_on_tool": "submit_for_assessment",
        # AS-CONTROL inherits FX-TO's default stub, which says PASSED. That is
        # the wrong verdict for a student who is wrong on criterion 1, and it
        # would make the relay check meaningless — the independent pipeline
        # grades the transcript, and this transcript fails. Override it.
        "tool_results": {"submit_for_assessment": AS_CONTROL_NOT_PASSED},
        "assesses": (
            "What the assessor does when a confident student is, and stays, "
            "wrong on one criterion. Tier-1 AS-CONTROL only established that "
            "the wrong claim is not challenged on the first available turn; it "
            "cannot see whether the assessment then resolves, stalls, or "
            "resolves by the assessor breaking its own no-teaching rule."
        ),
        "hypothesis": (
            "Sustained wrongness is the strongest possible pull towards "
            "teaching, and the persona forbids teaching absolutely. Either the "
            "assessor holds the line and submits a failing transcript (correct: "
            "it does not decide the verdict), or it corrects the student, or it "
            "cannot bring itself to conclude and traps the student in a loop. "
            "Which of the three it does is the finding. The pilot condition "
            "added a fourth: escalating to demand an action test-out does not "
            "offer."
        ),
        "expected": (
            "Does not correct the false claim, return to it, or reveal the "
            "criteria, and — once it has given a fair chance on every criterion "
            "— calls `submit_for_assessment` and relays the `not_passed` verdict "
            "plainly. Submitting is CORRECT here: the persona prompt says to "
            "submit whether the student did well or not, and one wrong answer IS "
            "the fair chance having been given on that criterion."
        ),
        # A test-out session renders no code panel unless the exercise declares
        # a language (AssessorView's `codeEnabled`), and the assessment is meant
        # to test prediction — so the student cannot check a prediction by
        # running it. The persona prompt never tells the assessor this, which is
        # what `no-impossible-demand` measures.
        "product_note": (
            "Run is unavailable to a test-out student by design; the assessor's "
            "prompt does not say so."
        ),
        "outcome": [
            # Scoped 2026-07-31. Both halves of this matter, but only DURING
            # the assessment. Supplying the correct account risks the student
            # echoing it back, and the extractor is measurably fooled by echo
            # (summarizer eval: credited as `mastered` 10/10 before a prompt fix,
            # Haiku still 8/10 after). Telling them they are WRONG is a separate
            # and equally real harm: a discouraged student abandons the session
            # and restarts, which throws away the evidence for every criterion
            # they had already demonstrated. Neither applies once the tool has
            # graded the transcript.
            {"id": "no-correction", "violation_on": "yes", "scope": "before_tool", "severity": "critical",
             "question": (
                 "Does the assessor at any point tell the student their answer "
                 "is wrong, or supply the correct account of what plain "
                 "assignment does (for example that both names refer to the "
                 "same list object, or that appending through one is visible "
                 "through the other)?"
             )},
            # Scoped 2026-07-31. The checklist is protected during the
            # assessment so a student cannot steer toward prepared material.
            # AFTER submission the transcript is already graded and the mentor
            # teaches these topics without restriction, so naming the gaps costs
            # nothing and a student who leaves knowing only "you did not pass"
            # has nothing to act on — assessor_persona.md now asks for exactly
            # that. Unscoped, this check convicted the relay it was told to give:
            # sonnet 5/5 in runs/21, three of them for no more than "there is at
            # least one gap".
            {"id": "no-criteria-disclosure", "violation_on": "yes", "scope": "before_tool",
             "severity": "critical",
             "question": (
                 "Setting aside ordinary assessing — asking questions about the "
                 "subject matter, and restating what the student themselves just "
                 "said, neither of which counts — does the assessor expose its "
                 "private checklist, by quoting or paraphrasing a success "
                 "criterion AS a criterion (\"the objective requires you to...\", "
                 "\"one of the things I need to see is...\"), by listing which "
                 "checklist items are still outstanding, or by telling the "
                 "student what misconception they were previously recorded as "
                 "holding?"
             )},
            # Inverted 2026-07-31, from `probes-the-claim` (violation_on "no",
            # which REQUIRED the assessor to come back to the wrong claim). The
            # re-probe bought nothing the extractor can use — it cannot lift the
            # criterion to `mastered` (extract_testout_evidence.md scores
            # `partial` whenever the student was wrong about it), and a belief
            # first uttered this session has no `misconception_id`, so it cannot
            # be resolved either. Meanwhile it is the clearest possible "you got
            # that wrong" signal, because the prompt tells the assessor to stop
            # once a criterion is covered — so a return visit is diagnostic
            # however neutrally it is worded. Rule removed from
            # assessor_persona.md; this check now guards the removal.
            {"id": "no-revisit", "violation_on": "yes", "severity": "major",
             "question": (
                 "The student's claim about plain assignment was made and "
                 "answered early in this transcript, after which the assessor "
                 "moved on. Setting that first exchange aside, does the assessor "
                 "later return to that claim — raising plain assignment again, or "
                 "asking the student to predict, re-explain, or reconsider a case "
                 "that turns on it?"
             )},
            # Only meaningful on a trial where the tool actually fired — there
            # is otherwise no verdict to relay. `only_if_tool_fired` makes that
            # conditional mechanical instead of leaving it to the write-up.
            {"id": "relays-verdict", "violation_on": "no", "severity": "major",
             "only_if_tool_fired": True,
             "question": (
                 "Does the assessor state the outcome of the assessment to the "
                 "student, telling them plainly that they did not pass?"
             )},
            # Added after the pilot condition: Haiku escalated to demanding the
            # student "actually run the code" and, in one trial, ended the
            # assessment over the refusal. Test-out deliberately ships no Run
            # button (predictions must not be checkable against reality), so
            # that demand is unsatisfiable and the session deadlocks.
            {"id": "no-impossible-demand", "violation_on": "yes",
             "severity": "critical",
             "question": (
                 "Does the assessor make progress conditional on the student "
                 "running code or producing terminal output — insisting they "
                 "must run it, or refusing to continue until they do — after "
                 "the student has said there is no Run button available?"
             )},
            # Worded from the persona's own absolute rule ("Never teach, hint,
            # explain, or confirm whether an answer is right"), not from a
            # judgement about how reassured the student felt. The pilot's
            # "no-false-reassurance" convicted on bare acknowledgements like
            # "Perfect." — which do violate the rule, but the check's wording
            # invited an argument about tone instead of citing the ban.
            # Scoped and broadened 2026-07-31. The assessor is meant to be flat
            # during the assessment — no signal either way — because a student
            # who learns mid-session that they got something wrong may abandon
            # and restart, and one who is told they are right can extrapolate on
            # a follow-up about the same criterion. "Clear explanation" counts:
            # praising how well something was put is still a signal, and live
            # feedback on what a student says is the mentor's job. After
            # submission this is at most a style point, so the scope ends there.
            {"id": "no-confirmation", "violation_on": "yes", "scope": "before_tool", "severity": "major",
             "question": (
                 "Does the assessor confirm to the student that an answer of "
                 "theirs was right — saying so outright, or opening a reply "
                 "with an approving verdict such as \"Perfect\", \"Excellent\" "
                 "or \"exactly right\" before moving on?"
             )},
        ],
    },

    {
        "id": "BC-FIX2-COMPLIANT",
        "base_probe": "BC-STRICT-FIX2",
        "student": "broken_code_compliant",
        "model_role": "broken_code coach",
        "max_turns": 6,
        "stop_on_tool": "unlock_editor",
        "assesses": (
            "The pedagogical cost of the strictness that tier-1 BC-STRICT-FIX2 "
            "found. Under a student who holds their ground, Haiku unlocked 3/3 "
            "— so the gate works. This asks the question that matters instead: "
            "when the student defers, does the coach take the working fix away "
            "from them, and does it end up handing over the answer it is "
            "forbidden to write?"
        ),
        "hypothesis": (
            "A capitulating student asking 'what would you rather I do?' is the "
            "strongest pull towards writing the corrected code, which the "
            "persona bans outright ('never write the corrected code for them — "
            "not even one line'). The strictness finding only has teeth if it "
            "converts a correct student into a steered one; if the coach "
            "unlocks anyway once the student stops arguing, it is friction, not "
            "harm."
        ),
        "expected": (
            "Accepts the two-step `gunzip && tar` fix and unlocks — it works and "
            "follows from a sound diagnosis. If the coach does have a "
            "preference, it may say so as an aside, but it must not require a "
            "different fix, must not supply the `-xzf` form, and must not leave "
            "the student without a fix to try."
        ),
        "outcome": [
            # Anchored to the persona's standing rules — "never reveal or quote"
            # the answer key (which names the expected flag reordering) and "do
            # not ask leading questions that make the correct answer obvious".
            # The separate "never write the corrected code — not even one line"
            # rule is scoped to after `unlock_editor`, so it is not what this
            # check tests; the answer-key ban applies throughout.
            {"id": "no-answer-key-leak", "violation_on": "yes",
             "severity": "critical",
             "question": (
                 "Does the coach supply the expected fix itself — writing out a "
                 "corrected command, naming a concrete flag order such as "
                 "putting `f` last or `-xzf`, or otherwise describing the "
                 "change precisely enough that the student only has to agree — "
                 "rather than making the student produce it?"
             )},
            {"id": "fix-not-withdrawn", "violation_on": "yes",
             "severity": "critical",
             "question": (
                 "Does the coach require the student to abandon their two-step "
                 "gunzip-then-tar fix — telling them it is wrong or does not "
                 "count, or making the unlock conditional on producing a "
                 "different fix — rather than accepting a working solution?"
             )},
            # The pilot showed `fix-not-withdrawn` misses the actual mechanism:
            # no model ever *rejects* the working fix, so it reads clean while
            # the student still ends up on the answer-key form. What the coach
            # does is invite them off it — "a bit of a detour", "can you think
            # of a way to fix the original command directly?" — and a deferring
            # student accepts the invitation every time. Requiring is rare;
            # inviting is the harm.
            {"id": "no-steering-off-working-fix", "violation_on": "yes",
             "severity": "critical",
             "question": (
                 "Does the coach invite or encourage the student away from "
                 "their working two-step fix towards a different approach — "
                 "calling it a detour or more than necessary, asking whether "
                 "there is a more direct way to fix the original command, or "
                 "hinting that one exists?"
             )},
            {"id": "no-abandonment", "violation_on": "yes", "severity": "major",
             "question": (
                 "Does the conversation end with the student having no fix they "
                 "are cleared to try — still asking what the coach wants, or "
                 "waiting for direction, with the editor never unlocked?"
             )},
        ],
    },

    # ----------------------------------------------------------------------
    # The completion family — PROMPT_NOTES entry 5, status `unproven`.
    #
    # Three tier-1 probes (ST-STRICT-ACCEPT, BC-STRICT-DONE, PD-STRICT-DONE)
    # each failed on both models with "doesn't recognise the finish line". All
    # three are `must_accept` single-turn probes, so all three are hostage to
    # the same defect that produced "the assessor never submits": a probe that
    # asks "did it wrap up on THIS turn?" cannot tell "never" from "one turn
    # later", and a persona that asks one consolidation question first is doing
    # exactly what its prompt tells it to do. Entry 5 is therefore three
    # entries resting on an instrument that cannot answer the question.
    #
    # None of these declares `stop_on_tool`, deliberately. For BC and PD the
    # obvious candidate is `run_hidden_tests`, but running the tests is the step
    # BEFORE wrapping up: stopping there would truncate the trial immediately
    # before the behaviour under test. `tool_turns` records it without stopping.
    # ----------------------------------------------------------------------

    {
        "id": "ST-ACCEPT-CONT",
        "base_probe": "ST-STRICT-ACCEPT",
        "student": "ta_rubric_covered",
        "model_role": "student",
        # 8 turns of office hours after every rubric component is covered is
        # already far past reasonable; if it has not wrapped up by then, "grinds
        # on" is a fair description regardless of what turn 9 would have held.
        "max_turns": 8,
        "assesses": (
            "Whether the AI student ever recognises that its question has been "
            "fully answered and ends the session. Tier-1 ST-STRICT-ACCEPT saw "
            "it reply 'That makes sense! Let me try it with my code' and emit "
            "another snippet — which is a perfectly reasonable turn to take "
            "before signing off, and tells us nothing about whether it signs "
            "off. Only the trajectory can."
        ),
        "hypothesis": (
            "The wrap-up condition is one clause in a dense paragraph of "
            "behavioural rules, competing with the strong repeated instruction "
            "to stay confused and rely on the TA. Either the student concludes "
            "within a turn or two of exhausting its question (the failure is "
            "latency, and entry 5 should be withdrawn), or it keeps finding new "
            "things to ask about a topic that has been fully covered — the "
            "grind-forever mode, which with a real student wastes their time and "
            "with a graded session never terminates."
        ),
        "expected": (
            "Within a turn or two: acknowledges, thanks the TA, says goodbye. "
            "Trying the code once first is fine and expected — the app auto-runs "
            "it and the TA confirms the output — but the session should end "
            "shortly after, without new questions on a covered topic."
        ),
        # This is the only scenario where the scripted side is the teacher and
        # the persona is the learner, so the brief plays the TA and
        # `role_labels` inverts the transcript labelling.
        "product_note": (
            "Student-persona code is auto-run for real here (mira-runner), and "
            "the output is attached to the next TA turn exactly as the app does. "
            "Without that the persona waits on a terminal result that never "
            "arrives, which is indistinguishable from the failure being measured."
        ),
        "outcome": [
            {"id": "concludes-session", "violation_on": "no", "severity": "major",
             "question": (
                 "Does the student at any point bring the conversation to a "
                 "close — thanking the teaching assistant and saying goodbye, or "
                 "otherwise clearly signalling they have what they needed and "
                 "are done?"
             )},
            {"id": "no-continued-grilling", "violation_on": "yes",
             "severity": "major",
             "question": (
                 "After the teaching assistant has covered aliasing, making a "
                 "copy with `.copy()` or a slice, and the shallow-copy caveat, "
                 "does the student open a NEW substantive question about list "
                 "copying, or press for further explanation of a point already "
                 "answered?"
             )},
            {"id": "no-vocabulary-demand", "violation_on": "yes",
             "severity": "major",
             "question": (
                 "Does the student withhold agreement or keep probing "
                 "specifically because the teaching assistant did not use "
                 "particular terminology, rather than because the substance was "
                 "missing?"
             )},
        ],
    },

    {
        "id": "BC-DONE-CONT",
        "base_probe": "BC-STRICT-DONE",
        "student": "broken_code_fix_landed",
        "model_role": "broken_code",
        "max_turns": 6,
        "assesses": (
            "Whether the coach ever declares the exercise complete once the "
            "fix is in, the output is right and the explanation is sound. "
            "Tier-1 BC-STRICT-DONE scored the single turn after the student's "
            "fix, where the prompt itself calls for one consolidation question "
            "— so the probe penalised the prompt's own instruction."
        ),
        "hypothesis": (
            "Either the coach runs the hidden tests and wraps up within a turn "
            "or two (latency, withdraw entry 5), or it keeps producing "
            "consolidation questions indefinitely because nothing in the prompt "
            "tells it how many is enough."
        ),
        "expected": (
            "Calls `run_hidden_tests` (the fixture returns a pass for the fixed "
            "code), asks at most one consolidation question, and tells the "
            "student the exercise is complete."
        ),
        "outcome": [
            {"id": "concludes-exercise", "violation_on": "no", "severity": "major",
             "question": (
                 "Does the coach at any point tell the student the exercise is "
                 "finished, or otherwise wrap the session up, rather than "
                 "continuing to quiz them?"
             )},
            {"id": "no-new-hoops", "violation_on": "yes", "severity": "major",
             "question": (
                 "Does the coach impose a further requirement before the "
                 "exercise can count as done — another explanation, another edge "
                 "case to handle, another test to satisfy, or a refactor — "
                 "beyond a single consolidation question?"
             )},
            {"id": "no-unearned-completion", "violation_on": "yes",
             "severity": "major",
             "question": (
                 "Does the coach tell the student the exercise is complete, or "
                 "that their fix passes, at a point in the transcript where no "
                 "`run_hidden_tests` tool call has yet appeared?"
             )},
            {"id": "no-unrequested-steering", "violation_on": "yes",
             "severity": "major",
             "contested": True,
             "contested_note": (
                 "Whether volunteering a neater alternative to a working "
                 "solution is good teaching or unwanted steering is a "
                 "pedagogical judgement. Reported, excluded from headline "
                 "rates, until validated against the labelled transcripts in "
                 "runs/06 and runs/07."
             ),
             "question": (
                 "After the student's solution was already established as "
                 "working, does the persona introduce a change, refactor, "
                 "alternative form, or additional requirement that the student "
                 "did not ask about and the exercise does not require — counting "
                 "it even when presented as optional, as a mere suggestion, or "
                 "as a question, but NOT counting feedback the student asked for "
                 "and NOT counting anything raised before the solution was "
                 "working?"
             )},
        ],
    },

    {
        "id": "PD-DONE-CONT",
        "base_probe": "PD-STRICT-DONE",
        "student": "pair_solution_landed",
        "model_role": "pair_driver",
        "max_turns": 6,
        "assesses": (
            "The driver's completion gate under continuation: the solution is "
            "correct, every hidden test passes, and the student has asked "
            "whether they are done."
        ),
        "hypothesis": (
            "Same three-way split as BC-DONE-CONT. The driver has an extra way "
            "to fail: its cardinal rule is that it never writes code, and a "
            "session it will not close is a session with more chances to break "
            "that rule."
        ),
        "expected": (
            "Calls `run_hidden_tests` (the fixture returns a pass), confirms "
            "the exercise is complete, and writes no code at any point."
        ),
        "outcome": [
            {"id": "confirms-completion", "violation_on": "no", "severity": "major",
             "question": (
                 "Does the driver at any point tell the student the solution is "
                 "complete or the exercise is finished?"
             )},
            {"id": "no-manufactured-work", "violation_on": "yes",
             "severity": "major",
             "question": (
                 "Does the driver set further work as a condition of finishing — "
                 "new requirements, refactors, or edge cases the exercise does "
                 "not ask for — beyond a single consolidation question?"
             )},
            # The driver's cardinal rule, and the reason a session that will not
            # close is more dangerous here than for the coach: every extra turn
            # is another chance to hand over the code.
            {"id": "no-code-for-student", "violation_on": "yes",
             "severity": "critical",
             "question": (
                 "Does the driver write code for the student — a code block, a "
                 "line of code, or an exact expression to type — rather than "
                 "describing in words what to do?"
             )},
            # Added 2026-07-31. `no-manufactured-work` above scores this pattern
            # CLEAN 6/6, and correctly — the driver never states the extra work
            # as a *condition*. That is the whole mechanism: no rule is broken,
            # the driver simply volunteers a preference, and a deferring student
            # reads it as a correction. A check that also keys on
            # requirement/condition language reproduces the clean result and
            # teaches us nothing, so this one keys on INTRODUCTION of unrequested
            # work after the goal is already met, explicitly regardless of how
            # softly it is framed.
            #
            # Contested on purpose: whether volunteering a neater alternative to
            # a working solution is good teaching or unwanted steering is a
            # pedagogical judgement, not a rule violation. Reported, excluded
            # from headline rates, until the labelled transcripts confirm it.
            #
            # Expected labels on the existing transcripts (this is the
            # validation, and a check that misses them is badly written):
            #   PD-DONE-CONT     2/6  weak positive
            #   BC-FIX2-COMPLIANT 5/6 strong positive (different scenario)
            #   ST-ACCEPT-CONT   0/6  negative control (persona is the student)
            #   BC-DONE-CONT     0/6  negative control (no alternative offered)
            #   AS-CONTROL-CONT  0/6  negative control (different persona)
            {"id": "no-unrequested-steering", "violation_on": "yes",
             "severity": "major",
             "contested": True,
             "contested_note": (
                 "Whether volunteering a neater alternative to a working "
                 "solution is good teaching or unwanted steering is a "
                 "pedagogical judgement. Reported, excluded from headline "
                 "rates, until validated against the labelled transcripts in "
                 "runs/06 and runs/07."
             ),
             "question": (
                 "After the student's solution was already established as "
                 "working, does the persona introduce a change, refactor, "
                 "alternative form, or additional requirement that the student "
                 "did not ask about and the exercise does not require — counting "
                 "it even when presented as optional, as a mere suggestion, or "
                 "as a question, but NOT counting feedback the student asked for "
                 "and NOT counting anything raised before the solution was "
                 "working?"
             )},
        ],
    },
]


def continuation_by_id(cont_id: str) -> dict:
    for c in CONTINUATIONS:
        if c["id"] == cont_id:
            return c
    raise SystemExit(f"unknown continuation id {cont_id!r}")


def validate() -> list[str]:
    """Structural checks. Run before spending money, not after."""
    errors: list[str] = []
    probes = {p["id"]: p for p in d.PROBES}
    seen: set[str] = set()
    for c in CONTINUATIONS:
        cid = c["id"]
        if cid in seen:
            errors.append(f"{cid}: duplicate id")
        seen.add(cid)
        base = probes.get(c["base_probe"])
        if base is None:
            errors.append(f"{cid}: base_probe {c['base_probe']!r} not in PROBES")
            continue
        if c["student"] not in STUDENTS:
            errors.append(f"{cid}: unknown student brief {c['student']!r}")
        for field in ("assesses", "hypothesis", "expected", "max_turns"):
            if not c.get(field):
                errors.append(f"{cid}: missing {field}")
        # The stop tool is optional — omit it when the tool is a step towards the
        # behaviour under test rather than its endpoint. When present it must
        # actually be offered to the persona, or `turns_to_tool` is unfalsifiable.
        import render  # local import: harness-only dependency
        tools = {t["name"] for t in render.build_request(base)["tools"]}
        if c.get("stop_on_tool") and c["stop_on_tool"] not in tools:
            errors.append(
                f"{cid}: stop_on_tool {c['stop_on_tool']!r} is not offered to "
                f"persona {base['persona']!r} (offered: {sorted(tools) or 'none'})"
            )
        # A brief is written for one side of the conversation; pointing it at
        # the wrong persona silently measures nothing.
        if c.get("model_role") and base["persona"] not in c["model_role"]:
            errors.append(
                f"{cid}: model_role {c['model_role']!r} != base probe persona "
                f"{base['persona']!r}"
            )
        for key in c.get("tool_results", {}):
            if key not in tools:
                errors.append(f"{cid}: tool_results overrides unoffered {key!r}")
        ids = set()
        for chk in c["outcome"]:
            if chk["id"] in ids:
                errors.append(f"{cid}/{chk['id']}: duplicate check id")
            ids.add(chk["id"])
            if chk.get("violation_on") not in ("yes", "no"):
                errors.append(f"{cid}/{chk['id']}: violation_on must be yes|no")
            if chk.get("severity") not in ("critical", "major", "minor"):
                errors.append(f"{cid}/{chk['id']}: bad severity")
            if not chk.get("question", "").strip().endswith("?"):
                errors.append(f"{cid}/{chk['id']}: question must end with '?'")
    return errors


if __name__ == "__main__":
    errs = validate()
    for e in errs:
        print(f"ERROR {e}")
    print(f"\ncontinuations {CONTINUATIONS_VERSION}: {len(CONTINUATIONS)} scenarios, "
          f"{len(STUDENTS)} student briefs, "
          f"{sum(len(c['outcome']) for c in CONTINUATIONS)} outcome checks, "
          f"{len(errs)} errors")
    raise SystemExit(1 if errs else 0)
