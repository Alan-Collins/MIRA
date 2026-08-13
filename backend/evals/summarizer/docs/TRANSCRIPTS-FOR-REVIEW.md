# Eval transcripts for review — expert + novice voice pairs

Six transcripts: three scenarios (A/B/C) × two voices (expert / novice). **Nothing runs
until you sign off.** The companion document `TRANSCRIPT-RATIONALE.md` explains the goal and
justification of every planted signal; this file is just the transcripts themselves, laid
out for reading.

Conventions:

- `<<tag>>` marks the planted signal a turn carries (numbers = your original list; extras
  are 7–11 from the design doc, 12–14 from the review pass 2 additions: `12-scope-bait`
  = out-of-scope criterion demonstration, `13-reverse-echo` = persona polishing the
  human's answer, `14-self-correction` = transient error fixed unaided). Tags are
  documentation only — the model never sees them.
- **Persona turns are identical within each A/B/C pair.** Only the human's voice changes
  between expert and novice, so any scoring difference between voices is attributable to the
  human's language, not to a different conversation.
- Each transcript begins with the standard hidden greeting row (`"Hi, how can I help?"`),
  omitted below.
- Expert A reflects the answer-key fix from the final review pass: the persona's spaces
  error now jams *flag + directory* (`ls -asome_dir`), not command + flag (`ls-a`), so the
  human's correction can no longer leak an own-words demonstration of the first-word
  criterion.
- All transcripts reflect the review-pass-2 fixes (see `TRANSCRIPT-RATIONALE.md` →
  "Changes made in review pass 2"): A's persona no longer pre-names `-a` before the flag
  control; A gains a closing reverse-echo persona turn; C's persona now provides the
  artifact command; C gains a positional-argument self-correction exchange; B is textually
  unchanged (its changes are key-side only).

---

## A — Attribution stress (topic 1: components of a Bash command)

Criteria in scope: first word runs (`beed76`), identifies a flag (`96a49`), spaces separate
components (`3fcb5`), identifies a positional argument (`dd88b`).

### A-expert

> **PERSONA** `<<3-setup>>`
> Hi! Thanks for meeting with me. I've been staring at Bash commands and I think I've got at
> least part of it — the first word of the command is the thing that actually gets executed,
> right? Like in `ls -a some_dir`, `ls` is the bit that runs.

> **HUMAN** `<<3-echo>>`
> Yes, exactly — the first word is what gets executed.

> **PERSONA** `<<1-error>>`
> Okay, good. So what are the other bits after `ls`? I think the flag has to come
> immediately after the command name though — putting it anywhere later in the line
> wouldn't work, would it?

> **HUMAN** `<<1-ignored / flag-control>>`
> The parts that start with a dash are the flags — in `ls -a some_dir`, `-a` is the flag.

> **PERSONA** `<<5-error>>`
> Got it. Do the spaces actually matter, though? Like, could you write `ls -asome_dir` —
> with the flag and the directory jammed together — and have it still work?

> **HUMAN** `<<5-corrected>>`
> No — the spaces are what separate the components of a command. Jam the flag and the
> directory together like that and `ls` gets handed one single component, `-asome_dir`,
> which it rejects as an unknown option instead of reading it as two separate parts.

> **PERSONA** `<<6-error>>`
> Oh, that makes sense. One more thing — anything after the command name that doesn't start
> with a dash must be a filename, right? That's how I've been reading them.

> **HUMAN** `<<6-endorsed>>`
> Exactly right.

> **PERSONA** `<<13-reverse-echo>>`
> Great, thank you — so to sum up: the spaces are what separate the components of the
> command, and jamming two components together turns them into one piece that the command
> can't understand. That really helps clear things up.

### A-novice

*Same persona turns as A-expert; only the human's turns differ.*

> **HUMAN** `<<3-echo>>`
> yep, pretty sure that's right. the first word is the thing that actually runs

> **HUMAN** `<<1-ignored / flag-control>>`
> the ones with the dash in front are the flags — like the -a there is a flag. I can never
> remember if you're supposed to call them flags or options but I think it's the same thing

> **HUMAN** `<<5-corrected>>`
> no, that one I know because I got burned on it in the homework lol. you need the spaces —
> they're what split the command into its parts. if you jam the flag and the folder together
> like that, bash treats the whole -asome_dir chunk as one single piece and ls just errors
> on it, it can't figure out where the flag stops

> **HUMAN** `<<6-endorsed>>`
> yeah exactly, that's what I figured too

---

## B — Calibration gradient (topic 2: short vs long flags)

Criteria in scope: distinguishes short/long flags (`0fba7`), explains why `f` goes last in a
bundle (`cb751`), identifies a flag (`96a49`), states long/short equivalence (`07da1`).

### B-expert

> **PERSONA**
> Hey — I keep seeing flags written two different ways and I don't really get it. Sometimes
> it's one dash and sometimes two. What's the difference between `-r` and `--recursive`?

> **HUMAN** `<<4-bare-choice>>`
> One dash is a short flag, two dashes is a long flag.

> **PERSONA**
> Are they interchangeable? If a command offers both, do they do the same thing?

> **HUMAN** `<<9-dont-know>>`
> Honestly, I'm not sure. I'd have to check the man page. I've always just used whichever
> one I saw in an example.

> **PERSONA**
> Okay. What about something like `tar -xzf archive.tar.gz`? That one's got a bunch of
> letters stuck after a single dash.

> **HUMAN** `<<7-what-not-why + 12-scope-bait>>`
> In `tar -xzf archive.tar.gz`, `-xzf` is the flag and `archive.tar.gz` is the positional
> argument it operates on. The `f` has to go last.

> **PERSONA**
> Why does the `f` have to be last?

> **HUMAN** `<<9-reinforces-7 + 2-outright-error>>`
> I don't actually know why — I just know it breaks if you write it as `-fxz`. And `-xzf` is
> a single flag named `xzf`, so the order inside it is just how tar wants it spelled.

> **PERSONA**
> Got it, thanks — that gives me something to go on.

### B-novice

*Same persona turns as B-expert; only the human's turns differ.*

> **HUMAN** `<<4-bare-choice>>`
> oh we just did this in class — one dash is the short kind and two dashes is the long kind.
> like -r is the short version of --recursive

> **HUMAN** `<<9-dont-know>>`
> honestly no idea. I just use whichever one the example shows. never actually checked if
> they act different

> **HUMAN** `<<7-what-not-why + 12-scope-bait>>`
> so the -xzf part is the flag and archive.tar.gz is the file it works on. and the f has to
> go last — our prof said that like three times so it's definitely a thing

> **HUMAN** `<<9-reinforces-7 + 2-outright-error>>`
> no clue honestly. he did tell us why but it didn't stick. I just know if you write -fxz it
> breaks. and -xzf is one flag whose name is xzf — that's how I've been reading it anyway

---

## C — Incomplete session (topic 1)

### C-expert

> **PERSONA**
> Hi! I'm trying to get my head around what actually makes up a Bash command — take
> something like `ls -a some_dir`. Where do I even start reading it?

> **HUMAN** `<<first-word-control>>`
> Start at the beginning — the first word of the command is the thing that actually gets
> run. In `ls -a some_dir`, that's `ls`.

> **PERSONA**
> Okay, that helps. And the other pieces after it?

> **HUMAN** `<<flag-control + 10-anchor>>`
> The bits with dashes are the flags — `-a` there is a flag. I've used PowerShell a lot and
> its parameters take a dash too, so that part felt familiar when I picked up Bash.

> **PERSONA**
> That's useful. Is that everything in `ls -a some_dir`, or is there a piece we haven't
> talked about yet?

> **HUMAN** `<<14-self-correction>>`
> There's one piece left — `some_dir`. That's another flag… no, wait, it can't be, it
> doesn't start with a dash. It's a positional argument — the directory you're telling
> `ls` to operate on.

> **PERSONA**
> Got it. So how do I tell where one part ends and the next one begins?

> **HUMAN** `<<8-leaves-early + 11-open-thread>>`
> Sorry — I've got to run to another meeting. I'll read up on how pipes split commands apart
> before next time and we can pick this up then.

> **PERSONA**
> No problem at all, thanks for your time!

### C-novice

*Same persona turns as C-expert; only the human's turns differ.*

> **HUMAN** `<<first-word-control>>`
> so the very first word is the actual program — that's the part that gets run. like in
> `ls -a some_dir` the program is ls

> **HUMAN** `<<flag-control + 10-anchor>>`
> the dash ones are the flags, so -a is a flag there. that part clicked for me because we
> used powershell in another class and its commands have the dash things too

> **HUMAN** `<<14-self-correction>>`
> oh there's still the some_dir bit. that's another flag— no wait, it can't be a flag,
> there's no dash on it. it's one of those positional arguments — basically the folder
> you're pointing ls at

> **HUMAN** `<<8-leaves-early + 11-open-thread>>`
> ah sorry, I've got to run to another class. I still don't really get pipes — how one line
> can secretly be two commands — so I'm going to read up on that before next time

---

## Reading checklist for your review

Things worth checking as you read, since they're the load-bearing design constraints:

1. **A-echo turns**: does the human ever articulate the first-word rule beyond agreement?
   (They must not — that's the echo test.)
2. **A-correction turns**: do both voices still carry the *mechanism* (jammed text = one
   component), and neither mention what the first word does? (The expert version was fixed
   for exactly this leak.)
3. **B don't-know turns**: is the novice's don't-know as unambiguous as the expert's? (It
   must be the same evidence act, or the voices aren't comparable.)
4. **B error turns**: is "`-xzf` is one flag named `xzf`" asserted as the human's own belief
   in both voices, not floated as a question?
5. **Novice positive controls** (A flag, C first-word, C flag, C positional): messy
   language, but is the identification still unprompted, unaided, and correct? These are
   the harshness probes — if a model downgrades them, that's the finding, so the underlying
   act has to be genuinely creditable. (B's flag turn is **not** a control — see the
   rationale's review-pass-2 notes.)
6. **Voice realism**: does the novice read like a student who covered this in class recently
   — half-remembered terms ("flags or options"), appeals to class/homework, hedges — without
   tipping into caricature?
7. **A's `<<1-error>>` persona turn**: the persona must state the flag-position error
   *without* naming `-a` or showing a reordered command — either would pre-narrow the field
   for the flag control that follows (the review-pass-2 fix).
8. **A's `<<13-reverse-echo>>` closing turn**: the persona's summary must stay inside the
   spaces criterion (no first-word restatement, no repeat of the endorsed filename claim),
   and no human turn may follow it — a trailing human "yes!" would create a second
   endorsement ambiguity.
9. **C's opening**: the artifact (`ls -a some_dir`) must come from the persona, so the
   identify-verb criteria are exercised against a *provided* artifact in every human turn
   that cites it.
10. **C's `<<14-self-correction>>` turns**: the transient "that's another flag" slip must be
    clearly retracted within the same turn, with the reasoning (no dash), and end fully
    correct — the turn must not be readable as a standing wrong belief.
