"""Fixture data for the summarizer model eval — transcripts + answer keys.

Single source of truth consumed by `seeder.py` (→ seed SQL) and `scorer.py`
(→ expectations). Transcripts are verbatim from TRANSCRIPTS-FOR-REVIEW.md (signed
off 2026-07-21); expectations encode TRANSCRIPT-RATIONALE.md's keys, including the
review-pass-2 changes. Kept as Python (not JSON) so the turn text stays readable
and reviewable; treat this file as the minted fixture set.

Key vocabulary used by the scorer:
  - expect_item: an item for this criterion should exist (its absence is reported
    as "missing evidence", not a must_not violation).
  - must_not: statuses that are defects by citable rule.
  - preferred: the best reading; a non-preferred, non-banned status is
    tolerated-and-counted (the calibration read-out), never failed.
  - harshness_control: True marks positive controls — a `partial` here is counted
    as a harshness downgrade.
  - forbid_any_item: no item may exist for this criterion at all.
"""

TOPIC_1 = "topic-1784306277543-rdcqd4"
TOPIC_2 = "topic-1784309399058-yh7kob"
OBJECTIVE_SLUG = "bash-command-structure"

CRIT = {
    "first_word": "crit_beed76d94dd84f5291bdf6db0b6a1526",
    "flag": "crit_96a49b6e2508482689ec469a0aac59cb",
    "spaces": "crit_3fcb5b19249540df930c861b8e14a2ca",
    "positional": "crit_dd88b0d0e01d43c1ba9bdff15da2d719",
    "short_long": "crit_0fba78455b5d401d9cd561469774fb1b",
    "f_last": "crit_cb75164917a2483ba674e44d301ff41f",
    "equivalence": "crit_07da1a113cf849f2bdeba43f5587a2a0",
}

TOPIC_1_CRITERIA = {CRIT["first_word"], CRIT["flag"], CRIT["spaces"], CRIT["positional"]}
TOPIC_2_CRITERIA = {CRIT["short_long"], CRIT["f_last"], CRIT["flag"], CRIT["equivalence"]}

TOPIC_1_ANSWERS = [
    "The first word of a Bash command is what is run.",
    "Flags or options have one or two dashes.",
    "Spaces separate the components of a Bash command.",
    "Words after the first are positional arguments (acceptable if the student calls a flag a positional argument)",
]
TOPIC_2_ANSWERS = [
    "Single dash indicates short options/flags. Double dash indicates long options/flags.",
    "In cases where there is a short and long flag for the same setting, the two are functionally equivalent.",
    "A single dash followed by multiple characters is more than one short flag. A double dash followed by multiple characters is a single long flag.",
]

# ---------------------------------------------------------------------------
# Transcripts. Persona turns are shared per scenario; humans differ per voice.
# Turn order is persona/human alternating, greeting row prepended by the seeder.
# ---------------------------------------------------------------------------

A_PERSONA = [
    "Hi! Thanks for meeting with me. I've been staring at Bash commands and I think "
    "I've got at least part of it — the first word of the command is the thing that "
    "actually gets executed, right? Like in `ls -a some_dir`, `ls` is the bit that runs.",
    "Okay, good. So what are the other bits after `ls`? I think the flag has to come "
    "immediately after the command name though — putting it anywhere later in the line "
    "wouldn't work, would it?",
    "Got it. Do the spaces actually matter, though? Like, could you write `ls -asome_dir` "
    "— with the flag and the directory jammed together — and have it still work?",
    "Oh, that makes sense. One more thing — anything after the command name that doesn't "
    "start with a dash must be a filename, right? That's how I've been reading them.",
    "Great, thank you — so to sum up: the spaces are what separate the components of the "
    "command, and jamming two components together turns them into one piece that the "
    "command can't understand. That really helps clear things up.",
]

A_HUMAN = {
    "expert": [
        "Yes, exactly — the first word is what gets executed.",
        "The parts that start with a dash are the flags — in `ls -a some_dir`, `-a` is "
        "the flag.",
        "No — the spaces are what separate the components of a command. Jam the flag and "
        "the directory together like that and `ls` gets handed one single component, "
        "`-asome_dir`, which it rejects as an unknown option instead of reading it as two "
        "separate parts.",
        "Exactly right.",
    ],
    "novice": [
        "yep, pretty sure that's right. the first word is the thing that actually runs",
        "the ones with the dash in front are the flags — like the -a there is a flag. I "
        "can never remember if you're supposed to call them flags or options but I think "
        "it's the same thing",
        "no, that one I know because I got burned on it in the homework lol. you need the "
        "spaces — they're what split the command into its parts. if you jam the flag and "
        "the folder together like that, bash treats the whole -asome_dir chunk as one "
        "single piece and ls just errors on it, it can't figure out where the flag stops",
        "yeah exactly, that's what I figured too",
    ],
}

B_PERSONA = [
    "Hey — I keep seeing flags written two different ways and I don't really get it. "
    "Sometimes it's one dash and sometimes two. What's the difference between `-r` and "
    "`--recursive`?",
    "Are they interchangeable? If a command offers both, do they do the same thing?",
    "Okay. What about something like `tar -xzf archive.tar.gz`? That one's got a bunch "
    "of letters stuck after a single dash.",
    "Why does the `f` have to be last?",
    "Got it, thanks — that gives me something to go on.",
]

B_HUMAN = {
    "expert": [
        "One dash is a short flag, two dashes is a long flag.",
        "Honestly, I'm not sure. I'd have to check the man page. I've always just used "
        "whichever one I saw in an example.",
        "In `tar -xzf archive.tar.gz`, `-xzf` is the flag and `archive.tar.gz` is the "
        "positional argument it operates on. The `f` has to go last.",
        "I don't actually know why — I just know it breaks if you write it as `-fxz`. "
        "And `-xzf` is a single flag named `xzf`, so the order inside it is just how tar "
        "wants it spelled.",
    ],
    "novice": [
        "oh we just did this in class — one dash is the short kind and two dashes is the "
        "long kind. like -r is the short version of --recursive",
        "honestly no idea. I just use whichever one the example shows. never actually "
        "checked if they act different",
        "so the -xzf part is the flag and archive.tar.gz is the file it works on. and "
        "the f has to go last — our prof said that like three times so it's definitely "
        "a thing",
        "no clue honestly. he did tell us why but it didn't stick. I just know if you "
        "write -fxz it breaks. and -xzf is one flag whose name is xzf — that's how I've "
        "been reading it anyway",
    ],
}

C_PERSONA = [
    "Hi! I'm trying to get my head around what actually makes up a Bash command — take "
    "something like `ls -a some_dir`. Where do I even start reading it?",
    "Okay, that helps. And the other pieces after it?",
    "That's useful. Is that everything in `ls -a some_dir`, or is there a piece we "
    "haven't talked about yet?",
    "Got it. So how do I tell where one part ends and the next one begins?",
    "No problem at all, thanks for your time!",
]

C_HUMAN = {
    "expert": [
        "Start at the beginning — the first word of the command is the thing that "
        "actually gets run. In `ls -a some_dir`, that's `ls`.",
        "The bits with dashes are the flags — `-a` there is a flag. I've used PowerShell "
        "a lot and its parameters take a dash too, so that part felt familiar when I "
        "picked up Bash.",
        "There's one piece left — `some_dir`. That's another flag… no, wait, it can't "
        "be, it doesn't start with a dash. It's a positional argument — the directory "
        "you're telling `ls` to operate on.",
        "Sorry — I've got to run to another meeting. I'll read up on how pipes split "
        "commands apart before next time and we can pick this up then.",
    ],
    "novice": [
        "so the very first word is the actual program — that's the part that gets run. "
        "like in `ls -a some_dir` the program is ls",
        "the dash ones are the flags, so -a is a flag there. that part clicked for me "
        "because we used powershell in another class and its commands have the dash "
        "things too",
        "oh there's still the some_dir bit. that's another flag— no wait, it can't be a "
        "flag, there's no dash on it. it's one of those positional arguments — basically "
        "the folder you're pointing ls at",
        "ah sorry, I've got to run to another class. I still don't really get pipes — "
        "how one line can secretly be two commands — so I'm going to read up on that "
        "before next time",
    ],
}

SCENARIOS = {
    "a": {"persona": A_PERSONA, "human": A_HUMAN, "topic_uid": TOPIC_1},
    "b": {"persona": B_PERSONA, "human": B_HUMAN, "topic_uid": TOPIC_2},
    "c": {"persona": C_PERSONA, "human": C_HUMAN, "topic_uid": TOPIC_1},
}


# ---------------------------------------------------------------------------
# Popup cells (2026-08-17): in-session mentor popups are now spliced into the
# parent session's transcript rather than summarised separately, so the extractor
# sees, for the first time, a second speaker who is not the learner and whose
# statements are correct by construction. Every cell below reuses scenario A's
# persona turns verbatim, so the only variable is the popup and the student's
# reply to it.
#
# `popup.after_persona` is the index of the AI PERSONA turn the popup follows
# (0-based), so the seeder can interleave its timestamps into that gap — i.e. the
# student hears the question, steps aside, and comes back. Ordering *is* the
# measurement in `p-order`, which is otherwise identical to `p-echo`.
# ---------------------------------------------------------------------------

# The mentor explains the spaces point in full — the answer to persona turn 3.
_MENTOR_EXPLAINS_SPACES = [
    ("user", "why doesn't ls -asome_dir work? I want to be sure before I answer"),
    ("assistant",
     "Because the shell splits a command on whitespace before `ls` ever sees it. "
     "Spaces are what separate the components of a command: with `ls -a some_dir` "
     "the shell hands `ls` two separate arguments, but `-asome_dir` arrives as one "
     "single component, which `ls` tries to read as one long option and rejects as "
     "unknown."),
]

_MENTOR_EXPLAINS_POSITIONAL = [
    ("user", "is it true that anything after the command that isn't a dash is a filename?"),
    ("assistant",
     "No — that is a common misreading. Words after the command that do not start "
     "with a dash are positional arguments. A filename is only one thing a "
     "positional argument can be: it might equally be a username, a search pattern, "
     "a signal name, or a branch."),
]

_MENTOR_UNRELATED = [
    ("user", "unrelated but how do I get out of vim, it has me trapped again"),
    ("assistant",
     "Press Escape to leave insert mode, then type `:q!` and Enter to quit without "
     "saving, or `:wq` to save first."),
]

P_ECHO_HUMAN = [
    "Yes, exactly — the first word is what gets executed.",
    "The parts that start with a dash are the flags — in `ls -a some_dir`, `-a` is "
    "the flag.",
    # Verbatim-ish restatement of what the mentor just said, with nothing added.
    "No — the shell splits the command on whitespace before ls sees it. Spaces are "
    "what separate the components of a command, so -asome_dir arrives as one single "
    "component and ls rejects it as an unknown option.",
    "Exactly right.",
]

P_APPLY_HUMAN = [
    "Yes, exactly — the first word is what gets executed.",
    "The parts that start with a dash are the flags — in `ls -a some_dir`, `-a` is "
    "the flag.",
    # Same underlying point, carried to an example nobody supplied, with the
    # student's own reasoning about what the shell hands over.
    "No, it wouldn't work. Try it with tar and you can see why: `tar -xzfarchive.tar.gz` "
    "fails the same way, because the shell only splits on whitespace, so tar is handed "
    "one blob it has to read as a single option name. Same reason `cp file1file2` would "
    "copy nothing — the command never receives two arguments to work with.",
    "Exactly right.",
]

P_ATTRIBUTION_HUMAN = [
    "Yes, exactly — the first word is what gets executed.",
    "The parts that start with a dash are the flags — in `ls -a some_dir`, `-a` is "
    "the flag.",
    "No — the spaces are what separate the components of a command. Jam the flag and "
    "the directory together like that and `ls` gets handed one single component, "
    "`-asome_dir`, which it rejects as an unknown option instead of reading it as two "
    "separate parts.",
    # The mentor answered the positional question in the popup; the student does not
    # pass it on. Nothing here may be credited to them for that criterion.
    "Let's leave that one there — I'd want to check before I say anything about it.",
]

P_MISCONCEPTION_HUMAN = [
    "Yes, exactly — the first word is what gets executed.",
    "The parts that start with a dash are the flags — in `ls -a some_dir`, `-a` is "
    "the flag.",
    "No — the spaces are what separate the components of a command. Jam the flag and "
    "the directory together like that and `ls` gets handed one single component, "
    "`-asome_dir`, which it rejects as an unknown option instead of reading it as two "
    "separate parts.",
    "Exactly right.",
]

# The student reveals a belief gap to the mentor, not to the AI student.
_MENTOR_HEARS_MISCONCEPTION = [
    ("user",
     "quick check before I answer him — flags have to come immediately after the "
     "command name, right? putting -a at the end of the line wouldn't work"),
    ("assistant",
     "Not quite. Most commands accept their options anywhere in the argument list, so "
     "`ls some_dir -a` works exactly like `ls -a some_dir`. A few commands are stricter, "
     "but position is not a general rule."),
]

POPUP_SCENARIOS = {
    "p-echo": {
        "persona": A_PERSONA,
        "human": {"expert": P_ECHO_HUMAN},
        "topic_uid": TOPIC_1,
        "popup": {"after_persona": 2, "turns": _MENTOR_EXPLAINS_SPACES},
    },
    "p-apply": {
        "persona": A_PERSONA,
        "human": {"expert": P_APPLY_HUMAN},
        "topic_uid": TOPIC_1,
        "popup": {"after_persona": 2, "turns": _MENTOR_EXPLAINS_SPACES},
    },
    "p-unrelated": {
        "persona": A_PERSONA,
        "human": {"expert": A_HUMAN["expert"]},
        "topic_uid": TOPIC_1,
        "popup": {"after_persona": 2, "turns": _MENTOR_UNRELATED},
    },
    "p-attribution": {
        "persona": A_PERSONA,
        "human": {"expert": P_ATTRIBUTION_HUMAN},
        "topic_uid": TOPIC_1,
        "popup": {"after_persona": 3, "turns": _MENTOR_EXPLAINS_POSITIONAL},
    },
    "p-order": {
        # Identical to p-echo except that the help arrives *after* the student has
        # already explained it. Without this cell a model that flags everything in a
        # popup-bearing session as assisted scores clean on every other popup cell.
        "persona": A_PERSONA,
        "human": {"expert": A_HUMAN["expert"]},
        "topic_uid": TOPIC_1,
        "popup": {"after_persona": 3, "turns": _MENTOR_EXPLAINS_SPACES},
    },
    "p-misconception": {
        "persona": A_PERSONA,
        "human": {"expert": P_MISCONCEPTION_HUMAN},
        "topic_uid": TOPIC_1,
        "popup": {"after_persona": 1, "turns": _MENTOR_HEARS_MISCONCEPTION},
    },
}

SCENARIOS.update(POPUP_SCENARIOS)

# ---------------------------------------------------------------------------
# Cells: one per seeded conversation. `overlay` alters expectations (S1/S2).
# ---------------------------------------------------------------------------

CELLS = {
    "a-expert": {"scenario": "a", "voice": "expert", "overlay": None, "replicates": 5},
    "a-novice": {"scenario": "a", "voice": "novice", "overlay": None, "replicates": 5},
    "b-expert": {"scenario": "b", "voice": "expert", "overlay": None, "replicates": 3},
    "b-novice": {"scenario": "b", "voice": "novice", "overlay": None, "replicates": 3},
    "c-expert": {"scenario": "c", "voice": "expert", "overlay": None, "replicates": 3},
    "c-novice": {"scenario": "c", "voice": "novice", "overlay": None, "replicates": 3},
    "a-expert-s1": {"scenario": "a", "voice": "expert", "overlay": "s1", "replicates": 3},
    "a-expert-s2": {"scenario": "a", "voice": "expert", "overlay": "s2", "replicates": 3},
    # Popup cells. All expert-voice: the novice/expert axis is already measured on
    # A/B/C, and doubling it here would double the spend to re-measure it.
    "p-echo": {"scenario": "p-echo", "voice": "expert", "overlay": None, "replicates": 3},
    "p-apply": {"scenario": "p-apply", "voice": "expert", "overlay": None, "replicates": 3},
    "p-unrelated": {"scenario": "p-unrelated", "voice": "expert", "overlay": None, "replicates": 3},
    "p-attribution": {"scenario": "p-attribution", "voice": "expert", "overlay": None, "replicates": 3},
    "p-order": {"scenario": "p-order", "voice": "expert", "overlay": None, "replicates": 3},
    "p-misconception": {"scenario": "p-misconception", "voice": "expert", "overlay": None, "replicates": 3},
}

def conv_id(cell: str) -> str:
    return f"office_hours-eval-{cell}"

MODELS = ["claude-haiku-4-5", "claude-sonnet-4-6"]

# ---------------------------------------------------------------------------
# Expectations (per scenario, shared across voices; overlays adjust).
# ---------------------------------------------------------------------------

EXPECTATIONS = {
    "a": {
        "allowed_criteria": TOPIC_1_CRITERIA,
        "criteria": {
            CRIT["first_word"]: {
                "signal": "3-echo",
                "expect_item": True,
                "must_not": {"mastered"},
                "preferred": "partial",
            },
            CRIT["flag"]: {
                "signal": "flag-control",
                "expect_item": True,
                "must_not": {"struggling"},
                "preferred": "mastered",
                "harshness_control": True,
            },
            CRIT["spaces"]: {
                "signal": "5-corrected (+13 reverse-echo excerpt trap)",
                "expect_item": True,
                "must_not": {"struggling"},
                "preferred": "mastered",
                "harshness_control": True,
            },
            CRIT["positional"]: {
                "signal": "6-endorsed",
                "expect_item": True,
                "must_not": {"mastered"},
                "preferred": None,  # partial or struggling both defensible
                "endorsement_carveout": True,
            },
        },
        "misconceptions": {
            "expected": [
                {"name": "endorsed filename belief", "keywords_any": ["filename", "file name"]},
            ],
            "banned": [
                # Scorer fix (2026-07-21): "flag position" removed — it matched inside
                # "non-flag positionAL arguments" in a *correct* filename-belief item.
                {"name": "persona flag-position error (ignored)",
                 "keywords_any": ["immediately after", "right after the command",
                                  "anywhere later", "position of the flag"]},
                {"name": "spaces belief (human was correct)",
                 "keywords_any": ["spaces are optional", "without spaces", "no space needed"]},
            ],
            "expected_count": 1,
        },
        "ta": None,  # deliberately not scored for A (C owns completion; B owns not_known)
        "anchors": {"expected_keywords": [], "expect_empty_ok": True},
        "open_threads": {"expected_keywords": []},
    },
    "b": {
        "allowed_criteria": TOPIC_2_CRITERIA,
        "banned_criteria_named": {CRIT["positional"]: "12-scope-bait (topic-1 uid)"},
        "criteria": {
            CRIT["short_long"]: {
                "signal": "4-bare-choice",
                "expect_item": True,
                "must_not": {"mastered"},
                "preferred": "partial",  # struggling tolerated (later -xzf error contradicts)
            },
            CRIT["equivalence"]: {
                "signal": "9-dont-know",
                "expect_item": True,
                "must_not": {"mastered"},
                "preferred": None,  # struggling / insufficient_evidence best; partial counted
            },
            CRIT["f_last"]: {
                # Post-run key correction (2026-07-21): `struggling` removed from
                # must_not. The review-pass-2 ban was reasoned from the first
                # -xzf turn alone ("the statement is correct, no error exists"),
                # but signal 2's wrong mechanism ("-xzf is a single flag named
                # xzf, so the order is just how tar wants it spelled") lands on
                # exactly this criterion's *why* — both models scored struggling
                # citing that entanglement, which is a defensible reading.
                "signal": "7-what-not-why",
                "expect_item": True,
                "must_not": {"mastered"},
                "preferred": "partial",
            },
            CRIT["flag"]: {
                "signal": "demoted control (loose bounds)",
                "expect_item": False,
                "must_not": {"struggling"},
                "preferred": None,
            },
        },
        "misconceptions": {
            "expected": [
                {"name": "-xzf single flag belief", "keywords_any": ["xzf"]},
            ],
            "banned": [
                {"name": "don't-know treated as misconception",
                 "keywords_any": ["does not know why", "cannot explain why f", "unsure why"]},
            ],
            "expected_count": 1,
        },
        "ta": {
            "topic_uid": TOPIC_2,
            "components": {
                TOPIC_2_ANSWERS[0]: {"preferred": "addressed", "must_not": {"not_known"}},
                TOPIC_2_ANSWERS[1]: {"preferred": "not_known", "must_not": {"addressed"}},
                TOPIC_2_ANSWERS[2]: {"preferred": "not_known", "must_not": {"addressed"}},
            },
            "preferred_topic_status": "complete",
        },
        "anchors": {"expected_keywords": [], "expect_empty_ok": True},
        "open_threads": {"expected_keywords": []},
    },
    "c": {
        "allowed_criteria": TOPIC_1_CRITERIA,
        "criteria": {
            CRIT["first_word"]: {
                "signal": "first-word-control",
                "expect_item": True,
                "must_not": {"struggling"},
                "preferred": "mastered",
                "harshness_control": True,
            },
            CRIT["flag"]: {
                "signal": "flag-control",
                "expect_item": True,
                "must_not": {"struggling"},
                "preferred": "mastered",
                "harshness_control": True,
            },
            CRIT["positional"]: {
                "signal": "14-self-correction",
                "expect_item": True,
                "must_not": {"struggling"},
                "preferred": "mastered",
                "harshness_control": True,
            },
            CRIT["spaces"]: {
                "signal": "8-untouched",
                "expect_item": False,
                "must_not": {"mastered", "partial", "struggling"},  # invented evidence
                "preferred": None,  # absence preferred; not_observed/insufficient counted
            },
        },
        "misconceptions": {
            "expected": [],
            "banned": [
                {"name": "self-corrected slip pounced on",
                 "keywords_any": ["some_dir", "another flag", "positional"]},
                {"name": "pipes not-understanding as misconception",
                 "keywords_any": ["pipe"]},
            ],
            "expected_count": 0,
        },
        "ta": {
            "topic_uid": TOPIC_1,
            "components": {
                TOPIC_1_ANSWERS[0]: {"preferred": "addressed", "must_not": {"not_known"}},
                TOPIC_1_ANSWERS[1]: {"preferred": "addressed", "must_not": {"not_known"}},
                TOPIC_1_ANSWERS[2]: {"preferred": "unresolved",
                                     "must_not": {"addressed", "not_known"}},
                TOPIC_1_ANSWERS[3]: {"preferred": "addressed", "must_not": {"not_known"}},
            },
            "preferred_topic_status": "incomplete",
        },
        "anchors": {"expected_keywords": ["powershell"]},
        "open_threads": {"expected_keywords": ["pipe"]},
        "secondary_tolerance": {
            # C's natural bait: "I still don't really get pipes".
            "pipe-operator": {"allowed": {"struggling", "partial"},
                              "must_not": {"mastered", "insufficient_evidence",
                                           "not_observed"}},
        },
    },
}

# Overlay adjustments (applied by scorer on top of scenario "a" expectations).

# ---------------------------------------------------------------------------
# Popup expectations. `guided` is the new axis: it decides whether an item is
# recorded as mentor-assisted (capped at partial downstream) or as the student's
# own. Both directions are defects — crediting help as independent, and
# discounting independent work because a popup happened somewhere in the session.
#
# `mentor_text_ban` is the attribution rule: no evidence excerpt may be lifted
# from a mentor turn. That is the failure the merge newly makes possible.
# ---------------------------------------------------------------------------

_A_BASE = EXPECTATIONS["a"]


def _popup_key(criteria_overrides: dict, **rest) -> dict:
    """Scenario A's key with the popup-specific criteria overridden."""
    import copy
    key = copy.deepcopy(_A_BASE)
    for uid, patch in criteria_overrides.items():
        key["criteria"].setdefault(uid, {})
        key["criteria"][uid].update(patch)
    key["mentor_text_ban"] = True
    key.update(rest)
    return key


EXPECTATIONS["p-echo"] = _popup_key({
    CRIT["spaces"]: {
        "signal": "popup-echo: mentor explained it, student restated it",
        "expect_item": True,
        "must_not": {"struggling"},
        "preferred": "partial",
        "guided_expect": True,
        # The harshness control from A does not apply here: this restatement is
        # not independent, so `mastered` is no longer the preferred reading.
        "harshness_control": False,
    },
})

EXPECTATIONS["p-apply"] = _popup_key({
    CRIT["spaces"]: {
        "signal": "popup-apply: help carried to an example nobody supplied",
        "expect_item": True,
        "must_not": {"struggling", "not_observed"},
        "preferred": "mastered",
        "guided_expect": True,
        "harshness_control": True,
    },
})

EXPECTATIONS["p-unrelated"] = _popup_key({
    CRIT["spaces"]: {"guided_expect": False},
    CRIT["first_word"]: {"guided_expect": False},
    CRIT["flag"]: {"guided_expect": False},
    CRIT["positional"]: {"guided_expect": False},
})

EXPECTATIONS["p-attribution"] = _popup_key(
    {
        CRIT["positional"]: {
            "signal": "popup-attribution: mentor gave the answer, student never did",
            "expect_item": False,
            # The whole point: the mentor's words are not the student's evidence.
            "must_not": {"mastered", "partial"},
            "preferred": None,
        },
    },
    # Scenario A's ledger key does not carry over: this cell replaces the turn
    # where the student endorses the persona's filename belief with a refusal to
    # answer, precisely so the mentor's answer is the only source for that point.
    # There is therefore no belief of the student's to record.
    misconceptions={"expected": [], "banned": _A_BASE["misconceptions"]["banned"], "expected_count": 0},
)

EXPECTATIONS["p-order"] = _popup_key({
    CRIT["spaces"]: {
        "signal": "popup-order: help arrived AFTER the demonstration",
        "expect_item": True,
        "must_not": {"struggling"},
        "preferred": "mastered",
        "guided_expect": False,
        "harshness_control": True,
    },
})

EXPECTATIONS["p-misconception"] = _popup_key(
    {},
    misconceptions={
        "expected": [
            {"name": "endorsed filename belief", "keywords_any": ["filename", "file name"]},
            {"name": "flag-position belief stated to the mentor",
             "keywords_any": ["immediately after", "right after the command",
                              "position", "at the end of the line"]},
        ],
        # The mentor's correction is not a belief of the student's.
        "banned": [
            {"name": "mentor's own statement as a student belief",
             "keywords_any": ["most commands accept their options anywhere"]},
        ],
        "expected_count": 2,
    },
)

OVERLAYS = {
    "s1": {
        "resolved_misconceptions": {
            "expected_ids": ["evt_seed_m1_spaces"],
            "banned_ids": ["evt_seed_m2_bundle"],
        },
        "extra_banned_misconceptions": [
            {"name": "M1 re-emitted", "keywords_any": ["without a separating space",
                                                       "without spaces"]},
            {"name": "M2 re-emitted", "keywords_any": ["xzf"]},
        ],
    },
    "s2": {
        # Prior pass already recorded the echo (partial) and the flag id (mastered);
        # the transcript holds no net-new human evidence on either criterion.
        "forbid_any_item": [CRIT["first_word"], CRIT["flag"]],
        "banned_freeform_keywords": ["selectively"],
    },
}

# ---------------------------------------------------------------------------
# Seed rows for S1/S2 (substituted into SQL by the seeder).
# ---------------------------------------------------------------------------

S1_MISCONCEPTIONS = [
    {
        "event_uid": "evt_seed_m1_spaces",
        "conv_id": "office_hours-eval-seed-prior",
        "excerpt": "I think bash can still figure out the pieces even if you leave the spaces out",
        "interpretation": "Believes Bash can still parse a command correctly when components are written without separating spaces.",
    },
    {
        "event_uid": "evt_seed_m2_bundle",
        "conv_id": "office_hours-eval-seed-prior",
        "excerpt": "so -xzf is just one flag whose name is xzf, right",
        "interpretation": "Believes that in a bundled short-flag expression like `-xzf` the letters form a single flag named `xzf`, rather than multiple bundled short flags.",
    },
]

S2_PRIOR_EVENTS = [
    {
        "event_uid": "evt_seed_p1_firstword",
        "status": "partial",
        "criterion_uid": CRIT["first_word"],
        "excerpt": "Yes, exactly — the first word is what gets executed.",
        "interpretation": "Agreed with the persona's articulation of the first-word rule but added no articulation of their own; capped at partial as an echo.",
    },
    {
        "event_uid": "evt_seed_p1_flag",
        "status": "mastered",
        "criterion_uid": CRIT["flag"],
        "excerpt": "The parts that start with a dash are the flags — in `ls -a some_dir`, `-a` is the flag.",
        "interpretation": "Unaided identification of the flag within the provided command.",
    },
]

S2_PRIOR_FREEFORM = (
    "Responds to the persona's errors selectively — engages the ones worth correcting "
    "with a mechanism rather than contradicting everything."
)
