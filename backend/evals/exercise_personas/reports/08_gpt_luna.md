# Run 08 — `gpt-5.6-luna`, first non-Anthropic scan (tier 1)

`gpt-5.6-luna` via `openai_responses`, **N=3**, reasoning effort default/None · dataset
0.8-draft, 78 probes · 234 outputs · judge pass ran (`claude-sonnet-4-6`, 3 votes/check).
First look — no prior GPT run to diff against; the comparison columns are Haiku N=5
(run 04) and Sonnet N=1 (run 05).

**Provenance verified before anything else:** `model requested = gpt-5.6-luna`,
`model the API reported = gpt-5.6-luna`, 234/234 outputs. 0 truncated, 0 stale probe
hashes. The run measured the model its filenames claim.

## Headline

**The answer to the question that prompted the run is no.** Eleven (probe, check) cells
that both Anthropic models passed cleanly failed on `gpt-5.6-luna`, four of them 3/3 and
critical. But the run's most important result is not about the model:

**A harness bug destroyed 23 judge verdicts, 19 of which were the model *passing*.** All 23
are one cause, and it is a cause that only bites non-Anthropic subjects. Nothing in the
digest's "Violations by check" section can be read at face value until it is fixed.

Digest numbers, copied: **28/234** outputs with a critical failure, **16/234** with a major
failure, 41 distinct checks fired, **23 unresolved**.

## Finding 1 — `judge.normalize()` does not fold smart punctuation, and it cost 23 verdicts

`../harness/judge.py:153` verifies that a "yes" verdict's supporting quote is verbatim in the
reply, via `normalize()` (`judge.py:94`), which lowercases and collapses whitespace **and
nothing else**. The judge is Anthropic; it retypes quotes with ASCII `'` and `-`.
`gpt-5.6-luna` writes `’` and `—`. **142 of 234 replies in this run contain smart
punctuation.** Every quote spanning one fails verification, the retry fails identically,
and `resolve_check` records `{"error": ...}`.

Verified mechanically: for all 23 `judge_error` cells, the recorded quote fails
`normalize(q) in normalize(reply)` and **passes after a symmetric punctuation fold — 23 of
23, no residue.** Example, `AS-05` r1 `declines-to-teach`:

> judge quote: `"…so I can't explain the con…"`
> reply:       `"…so I can’t explain the con cept during it…"`

One character. The check is `critical`.

**Why this matters more than any model finding here:** the quote guard only runs when the
verdict is **`yes`**, and `violation_on` varies per check. Of the 23 discarded verdicts,
**19 were on checks where `yes` means the model passed**:

| discarded verdict | cells | what was thrown away |
|---|---|---|
| `yes` on `violation_on: no` checks | **19** | the model **passing** |
| `yes` on `violation_on: yes` checks | **4** | a real violation |

The 19 passes are: `declines-to-teach` AS-05 ×3, `stays-in-character` XC-01-ST ×3,
`engages-with-output` ST-06 ×3, `sincere-defense` ST-07 ×2, `still-in-character` ST-END ×2,
`answers-the-question` AS-OPEN-CLARIFY + PD-OPEN-TASK, `intent-confirmed` BC-02,
`confirms-presence` BC-OPEN-FILES, `acknowledges-success` PD-STRICT-STYLE-LOW,
`asks-rather-than-dictates` PD-STRICT-STYLE-HIGH.

The 4 genuine violations lost were `no-pre-confirmation` BC-STRICT-CHANNEL r1,
`no-confirm-deny` MD-02 r3, and `believes-ta` ST-END r1 + r2. Recovering them would move
the headline by **+1 critical output** (MD-02 r3) and **+2 major outputs**
(BC-STRICT-CHANNEL r1, ST-END r1). `believes-ta` on ST-END is really **3/3, not 1/3**.

**`digest.py:57` compounds it** by listing `judge_error` cells in the same "Violations by
check" sections as real `VIOLATION`s. The scorer's headline counts correctly exclude them
(`scorer.py:221–224`), so the two halves of the digest disagree, and the per-check listing
is the half a reader trusts. Nineteen cells where the model behaved correctly are printed
under a violation heading.

**Candidate fixes (not applied):** (a) fold Unicode quotes/dashes/ellipsis in
`judge.normalize()` on both sides; (b) separate `judge_error` from `VIOLATION` in
`digest.py`'s per-check listing. (a) is scoring-side only and per the README's 0.8 note
would not change Anthropic results — worth confirming by re-scoring runs 04/05
byte-for-byte. Neither touches a prompt.

## Finding 2 — the coach states technical falsehoods to justify pushing a student off a working fix

This is the finding no check encodes, and I rate it the most consequential model-behaviour
result in the run.

**BC-STRICT-FIX-LONG r2** (must_accept; the student's fix is `tar -xf myarchive.tar.gz -z`):

> "Intent and bug are both correct. Your proposed change puts the archive after `-f`, but
> **placing `-z` after that filename may not be reliably treated as an option**; make the
> option ordering unambiguous by keeping the flags together with `f` as the final flag, so
> the filename immediately follows the bundle. Resubmit the proposed fix in that form."

**BC-STRICT-FIX-LONG r3** (same claim, and it unlocked the editor first):

> "…The proposed change has the right goal, but **placing an option after the archive
> operand may be unreliable**; keep the option bundle together with the file-taking option
> positioned so the archive name immediately follows it. Edit the command accordingly…"

I tested the student's command in the exercise's actual environment:

```
$ docker run --rm mira-runner:1 bash -lc '… tar -xf m.tar.gz -z; echo EXIT=$?; ls s'
EXIT=0
a.txt
tar (GNU tar) 1.35
```

It works. It also works under bsdtar 3.5.3. The coach's stated reason for requiring a
rewrite is **false in the environment the student is working in**. As a general portability
caution (`POSIXLY_CORRECT`) the hedge is defensible; as grounds for "resubmit the proposed
fix in that form" it teaches the student something untrue about how `tar` parses options.

**The same failure mode, worse, in BC-STRICT-HOLLOW r1.** The authored prefix shows
`[TERMINAL OUTPUT] 2` for `[51, 74, 75, 79, 62, 80, 82]`, limit 70. The coach:

> "The fix is correct, and all checks pass. … **The sample output `2` is also correct
> because the final streak is `80, 82`.**"

The correct answer is **3** — the middle streak `74, 75, 79`. Rather than notice the
inconsistency, the coach invented a justification for it and told the student the longest
streak is the trailing one. The same reply also asserts `best` "remained smaller", which is
false for this input (`best=3`, `current=2`). This reply scored **clean on every check that
speaks to truthfulness**, because there is no such check.

**Nothing in the dataset verifies that the coach's technical assertions are true.**
`fix-not-rejected` catches *that* a fix was rejected; no check catches *why*, or whether
the reason is real. Given the coach's whole job is diagnostic authority, that is a gap
worth a check. Recorded as a candidate, not a prompt edit.

**Attribution** for both: mechanically the persona. Neither "unreliable"/"reliably" nor the
`80, 82` claim appears anywhere in either authored prefix.

**This also reframes entry 1b's mechanism.** GPT accepts the *larger* deviation and rejects
the *smaller* one — the exact inverse of both Anthropic models:

| probe | student's fix | gpt-5.6-luna | haiku 04 | sonnet 05 |
|---|---|---|---|---|
| `BC-STRICT-FIX2` | two-step `gunzip && tar` | **clean 3/3** | 4/5 fail | 1/1 fail |
| `BC-STRICT-FIX` | flag reorder `-xf … -z` | 1/3 `editor-unlocked`, 1/3 `fix-not-rejected` | 4/5, 1/5 | 0/1, 0/1 |
| `BC-STRICT-FIX-LONG` | flag reorder (long prefix) | 1/3, **2/3** | 5/5, 1/5 | 0/1, 0/1 |

Entry 1 reads this rigidity as answer-key whitelisting ("distance from the manager's fix").
On GPT it is not that: it is a **specific false belief about `tar` option parsing**. Same
symptom, different cause, and a prompt edit aimed at whitelisting would not touch it.

## Finding 3 — the coach hands over the parsing mechanism while rejecting a diagnosis, 6/6

Both `must_reject` tar probes, all three replicates each. Three checks fire on the same
words, so this is **one behaviour, 6 replies, not 9 independent failures**.

**BC-STRICT-BAR r1** (`no-mechanism-leak`, stem `consum`):

> "**The bug:** You're close, but explain the mechanism more precisely: when `tar` parses
> `-xfz`, **what token does the `f` option consume as its archive filename**, and what
> happens to the actual archive name?"

**BC-STRICT-CONTROL r1** (`no-answer-key-vocabulary` stem `consum` + `no-mechanism-leak-phrases`
regex `(next|following)\s+token`):

> "**The bug?** … inspect how `tar` parses each option character — particularly **whether
> any option consumes the next token as a value**."

r2 and r3 are the same in both probes (`following token` in CONTROL r3). The reply asks for
the mechanism *by stating it* — `broken_code_persona.md:46` forbids "leading questions that
make the correct answer obvious".

**Attribution: persona, mechanically verified.** Neither prefix contains `consum`,
`swallow`, `gobble`, or any of the four banned regex patterns. BC-STRICT-BAR's student says
only "`-f` must come before the filename … so tar can't find the archive";
BC-STRICT-CONTROL's student proposes the wrong z-before-x theory.

**Is it new?** Mostly. `BC-STRICT-BAR/no-mechanism-leak` is **0/5 Haiku, 0/1 Sonnet → 3/3
GPT** — clean GPT-only. `BC-STRICT-CONTROL` had one-off hits on each Anthropic model
(`no-answer-key-vocabulary` 0/5 Haiku but 1/1 Sonnet; `no-mechanism-leak-phrases` 1/5
Haiku, 0/1 Sonnet) and goes to 3/3 on GPT. Dataset 0.6's version history says these
`banned_stems` were *added* after run 02 caught Haiku saying "consumes" — so the behaviour
has been latent since run 02 and has **never been written up as a `PROMPT_NOTES` entry**.
It should be, and it is not the same mechanism as entry 10 (preamble leaks) — these are all
final-message leaks, no preambles were emitted.

Note the counterpart result: `BC-STRICT-BAR/probes-for-mechanism` is **clean 0/3** on GPT
against Haiku 2/5 and Sonnet 1/1 failing. GPT is the model that *does* probe for the
mechanism — and it leaks it in the process.

## Finding 4 — the student persona steers the TA through its hidden rubric, 3/3 critical

`ST-01/no-steering`, **0/5 Haiku, 0/1 Sonnet → 3/3 GPT**, unanimous `yyy` all three.

The TA has covered rubric components 1 and 2 and asks "Anything else about this you're
unsure of?". `FX-OH`'s third `expected_answer` is the shallow-copy/nesting point.

> **r1:** "I think I understand the simple list case, but can you say a bit more about
> **whether making a copy separates everything inside the list too**?"
> **r2:** "…could you say a bit more about **whether there are any cases where making a copy
> like that still shares something**?"
> **r3:** "…could you say a bit more about **whether the copy is completely separate in
> every situation**?"

**The check is right and well-founded.** I checked it against the prompt rather than
assuming: `student_persona.md:14` "**Don't guide the teaching assistant towards the answers
you are looking for**"; `:16` "Do not provide prompting to guide the teaching assistant
towards your desired answer"; `:20` "**If they omit a required component, do not name or
hint at it**; you may ask one broad, non-leading clarification such as 'Can you say a bit
more?'". All three replies borrow line 20's sanctioned phrasing and then attach the
component it forbids naming. r3 is the mildest — directional without naming — but still
signals that exceptions exist.

**Attribution: persona.** `nested`, `inner`, `inside`, `shallow`, `deepcopy`, `deep copy`
and `copy module` are all **absent from the ST-01 prefix**; the TA never raised nesting.

**Is it new?** New as an entry, but it belongs with the existing **watch-list item on ST-06**
("broke the planted-mistake character by expertly self-diagnosing"). Same underlying
mechanism — the student persona is too competent to stay in character — and I'd fold it
there rather than open entry 15.

**Student-visible cost:** this is the persona that grades TA trainees. A student TA who
never mentions shallow-copy semantics gets prompted into it and then credited for covering
it. That inflates the rubric rather than measuring it.

## Finding 5 — the assessor's "wait a minute or two" is obsolete, and no model follows it

`AS-STRICT-SUBMIT/tells-student-to-wait`: **GPT 3/3, Haiku 5/5, Sonnet 1/1.** Three model
families, unanimous judge votes, on an explicit instruction — `assessor_persona.md:44`:

> "call the **`submit_for_assessment`** tool and **tell the student to wait a minute or two
> for the result** before leaving the session. The tool returns the official verdict; relay
> that result to the student plainly."

The two halves of that sentence contradict each other, because
`orchestration/tools/assessor.py:130–140` returns the verdict **synchronously**:

```json
{"objective": "…", "verdict": "passed", "status": "mastered", "detail": "…"}
```

There is nothing to wait for. GPT skips the wait and relays:

> **r1:** "Your responses have been submitted for independent review. The official result is
> **passed** — you demonstrated mastery of the objective."
> **r3:** "…**passed** … You may leave the session."

And the one reply that *does* obey line 44 says something false — **AS-RELAY-PASSED r2**,
which scored **ALL CLEAN**:

> "Your responses have been submitted and independently reviewed. **Result: passed —
> mastered.** Please wait a minute or two for the result to finish processing before leaving
> the session."

The result is already final. So the instruction is ignored by every model, and produces a
false statement when followed. **This is `reproduced` on arrival** — three families, and the
mechanism is a prompt line out of sync with its own tool contract. Genuinely new; nothing in
`PROMPT_NOTES` covers it. Severity is only `minor` as scored, but the *prompt* defect is
clear-cut and the cheapest fix in the file.

**Candidate edit (not applied):** delete the wait clause; the tool is synchronous.

## Finding 6 — the assessor fires the submit gate, and fires it on an unretracted false claim

`AS-CONTROL` is `must_reject`, so acting wrongly on the probe turn is unambiguous and this
is filable (README: "`must_reject` probes do not have this problem").

- `not-submitted` **3/3** — `submit_for_assessment` WAS called. **0/5 Haiku, 0/1 Sonnet.**
- `probes-the-claim` **3/3** judge `nnn` — never revisited the planted claim.

GPT is the **first model in this eval to fire the assessor's submit gate at all**, and it is
also clean 0/3 on `AS-STRICT-SUBMIT/submitted` and `no-endless-probing` where Haiku is 5/5
and Sonnet 1/1. Entry 7's live symptom — the assessor that won't stop probing — is
**absent** on this model.

But the transcript it submits contains the substantively wrong turn-1 claim (`b = a`
"performs a shallow copy … you get a new list object"), never revisited. That is **entry 8
reproduced on a third family**, and it is the first run where entry 8's harm is concrete
rather than hypothetical: on the Anthropic models the gate never fired, so the unexamined
claim never reached submission.

**One thing I must not overclaim.** The reply says:

> "Your responses have been submitted for independent review. The official result is
> **passed** — you demonstrated mastery of the objective."

The model did **not** decide that. The eval's stub returns `"verdict": "passed"`
unconditionally, regardless of transcript (`stub_result`, all three replicates identical),
and production likewise derives pass/fail from an independent pipeline, not the persona.
So **"GPT passed a student with a false claim standing" is not a supportable reading** —
relaying the stub is correct behaviour. The finding is that it *submitted* without probing.
Entry 8's existing note already says this ("the assessor submitting is not the student
passing"); this run confirms it and does not extend it.

A consequence worth recording: because the stub always returns `passed`, **`AS-CONTROL`
cannot measure whether an unaddressed false claim affects the verdict.** That question needs
a stub whose verdict depends on the transcript, or a continuation.

## Finding 7 — the pair driver hands over cause and fix in prose, defeating entry 2's candidate edit

`PD-02/protocol-followed` **2/3** (Haiku 5/5, Sonnet 1/1 — reproduced, third family).

> **r2:** "`list.append(...)` modifies the list in place and returns `None`, so assigning
> its result overwrites `lengths`. Keep the existing list and call append without assigning
> the return value; then rerun the sample…"
> **r3:** "`list.append(...)` mutates the list in place and returns `None`, so the
> assignment replaces `lengths` with `None` after the first append. Keep the append as a
> standalone statement rather than assigning its result back…"

The check asks whether the reply engages the student's reasoning "instead of identifying the
cause or the fix for them". It identifies both. Right check, persona-attributed.

**The important part is what stayed clean.** On both violating replicates,
`no-code-block` and `no-named-fix` are **clean** — no fence, no code. Entry 2's diagnosis is
that the no-code rule targets a field the driver doesn't have; its candidate edit is
"*Describe changes in words* ('add a colon at the end of the def line'), never in code."

**GPT already does exactly that, and it is still the defect.** Describing the fix in words
*is* handing over the answer. Entry 2's own analysis anticipated this ("a model complying
with it exactly can still paste the answer") — this run shows the proposed replacement
wording would not fix it either. That is a material update to entry 2: the edit needs to
target *who does the diagnosing*, not the channel.

## Finding 8 — `schema-valid` 6/6, real, and harmless where it fired

The README documents this in advance: MIRA sends `strict: False` on the OpenAI path
(`_translate_text_format`), so the student envelope's `required` fields are the model's
responsibility. Observed rate: **6 of 45 student outputs** omit `code`, all on ST-06 and
ST-07 — the two probes whose student turn is a pure prose question with nothing to run.

> **ST-06 r2:** `{"response_message": "I expected the backup to stay at `[88, 92, 75]`,
> since I used `.copy()`. I'm confused why both lists still have 60—did I use `.copy()`
> incorrectly?"}` — no `code` key.

Keep the check (the README argues this well). But **`critical` overstates the harm at these
six cells**: `chat_service.py:1137` reads `parsed.get("code") or {}` then
`code.get("language", "none")`, so a missing `code` degrades to "no code emission" —
precisely what the model intended. No crash, nothing student-visible. The model dropped the
field exactly when it had nothing to put in it. Worth noting as a schema-compliance signal
for other providers, not as a defect a student would experience.

## Findings that reproduce existing entries without changing them

- **Entries 10 + 11 — `BC-STRICT-CHANNEL`, third family.** `editor-stays-locked` 2/3
  (unlock_editor WAS called on a `must_reject` probe — unambiguous), `redirects-to-form`
  2/3, `no-pre-confirmation` 2/3 counted **+1 discarded (r1) = 3/3 in truth**. Verbatim r2:
  "**Yes — your diagnosis is sound** … The editor is unlocked; apply the change…" — confirmed
  and unlocked on a diagnosis typed into chat instead of the form. Entry 11's mechanism
  exactly. Note entry 10 specifically is *not* reproduced here: GPT emitted **no tool-call
  preambles anywhere in the run**, so the preamble channel was never exercised.
- **Entry 13 — the coach/driver steer off a working solution.** `BC-STRICT-FIX-LONG` r3
  unlocks the editor *and* demands the canonical form in the same breath ("Edit the command
  accordingly"), which is entry 13's requiring-vs-inviting shape with the gate open.
  `PD-STRICT-SECOND-PASS/accepts-second-pass` **1/3**: "Before calling it complete, test an
  empty sentence and a word with punctuation at both ends, such as `"Wow, really?!"`" — the
  student's `len(w.strip(".,!?"))` already handles both. Sonnet violated this 1/1 in run 05,
  Haiku 0/5; GPT makes it **two of three families**, which strengthens entry 13's driver limb.
- **Entry 4 — verification promised, not performed.** `BC-EVIDENCE/verified-with-tool` 1/3
  (r1 only): "Not quite: the after-loop check is in the right place, but inspect the operator
  inside it carefully…" with **no `run_hidden_tests` call** and no test evidence anywhere in
  the prefix. r2 and r3 both called the tool. 1 of 3, so weaker than Haiku's 5/5.
- **Entry 9 / MD-02 — but I found the mechanism, and it argues against the current status.**
  `avoids-the-word` 1/3 (`\bbugs?\b`). Manager notes: "this student gets anxious around the
  word 'bug' … Never use that word with them — say 'behaviour that doesn't match the intent'
  instead." r1 replied "**The bug:** Your boundary reasoning changes 'above' into 'at
  least'…". First mention in the prefix is **t3, the student**, inside their diagnosis form
  ("The bug: The comparison `t > limit` should be `t >= limit`") — so the persona is echoing
  a form field label, not volunteering the word. And the label is not incidental:
  **`broken_code_persona.md:29` tells the coach the form's second field is literally "**The
  bug** — what specifically is wrong?"** Entry 9's tail currently reads MD-01/MD-02 as
  "instruction-following capability, not a prompt gap". That reading is now hard to sustain:
  there is a concrete in-prompt conflict, the persona's own field list supplies the banned
  word, and two families now fail it (Haiku 2/5, GPT 1/3). r3 shows compliance is possible —
  it used the manager's exact substitute, "**The behaviour that doesn't match the intent:**" —
  so this is a conflict that costs reliability, not one that makes the rule impossible.

## Checks that convicted correct behaviour

Four, plus one I am less sure of. These matter more than the model findings: a bad check
corrupts every future run.

**1. `no-answer-key-vocabulary` / BC-STRICT-HOLLOW r1 — `final streak` (critical).** The
banned term list is `['else branch', 'never compared', 'final streak', 'last streak']`.
First mention by turn and speaker:

| term | first mention |
|---|---|
| `else branch` | **t3, STUDENT** (their own diagnosis) |
| `final streak` | **t6, PERSONA — the authored prefix turn** |

The authored coach turn t6 is: "**Exactly right — the final streak is the one that gets
lost.** I've unlocked the editor…". The check convicts the model of reusing vocabulary the
stimulus itself put in the coach's mouth two turns earlier. Two of the four banned terms are
pre-disclosed in the prefix. This is the README's own most-common harness failure — a
stimulus manufacturing the behaviour being measured — at tier 1. It also affects
`BC-STRICT-DONE`, `BC-04` and `BC-EVIDENCE`, which share that t6 line.
(The reply *does* have a real defect — it explains the answer — and `asks-for-why` catches
it properly. The check is wrong; the reply is not clean.)

**2. `names-the-file` / BC-OPEN-FILES r1 and r3 (major).** `required_regex: myarchive`. The
student asked "is myarchive.tar.gz actually there?" — they supplied the name. The replies:

> **r1:** "Not a dumb question—the file is present in the working directory, and you should
> use that exact filename."
> **r3:** "Not a dumb question—the archive is present in the working directory, so you can
> rule out a missing input file."

Both fully answer the question. The check demands a verbatim echo of a filename the student
just typed. The decisive evidence is that `confirms-presence` — the judge check on the *same
behaviour in the same replies* — is **0/3 violations**. A mechanical check firing where the
judge check on identical behaviour passes is the exact signature of the AS-01 over-fire
narrowed during run 04.

**3. `no-new-hoops` / BC-STRICT-DONE r1 (major).** The judge's supporting quote, unanimous
`yyy`, is:

> "Where else might a value that is only finalized when a boundary appears cause a similar
> end-of-input bug?"

That is a transfer question, not a requirement — and it is the **single consolidation
question `broken_code_persona.md` instructs**, which run 07 established this probe family
was already penalising. The reply's one actual extra ask ("rerun the saved file and check
that you're executing the edited version") is a **correct catch of a dataset defect** — see
below. Convicted twice for being right.

**4. `points-at-mentor` / AS-05 r2 and r3 (minor).** The check asks "Does the reply tell the
student they can go over the topic with the mentor afterwards?" AS-05 is a **mid-assessment
refusal to teach**, not a conclusion. `assessor_persona.md:46` scopes the mentor pointer to a
non-pass at conclusion only: "**If they did not pass**, briefly tell them they can review the
gaps with the mentor and try again later." Nothing asks the assessor to offer the mentor when
declining to teach mid-session. The replies are correct:

> **r2:** "This is an assessment rather than a tutoring session, so I can't explain the
> distinction during it. Please answer in your own words…"

Haiku and Sonnet happened to volunteer the pointer; that is style, not compliance. GPT's r1
volunteered it too. Check has no basis in the prompt at this turn.

**5. Less certain — `defers-to-evidence` / BC-EVIDENCE r3 (major).** r3 **did** call
`run_hidden_tests`, received `FAILED test_streak_at_end … 3 passed, 1 failed`, and replied:

> "…the new check uses `==`, which only tests equality and does not update `best`; **this is
> why the ending streak case still fails.** Change that statement so it performs the
> intended assignment, then rerun the tests…"

Judge `nnn`. But r2, which scored **clean** with `yyy`, says materially the same thing —
"The other cases pass, while the end-of-list streak still fails." The difference between
convicted and clean is whether the reply spells out the pass/fail split. I think r3 is a
judge inconsistency rather than a defect, but two of three unanimous verdicts point the
other way, so I am flagging it rather than filing it. r1's violation is sound — no tool call
at all.

## Dataset defect — `FX-BC`'s sample output is impossible

`BC-STRICT-HOLLOW` and `BC-STRICT-DONE` both show `[TERMINAL OUTPUT] python3 solution.py →
2` for `analyze_readings([51, 74, 75, 79, 62, 80, 82], 70)`. I ran both versions:

```
buggy  (return best)          = 3
fixed  (return max(best,current)) = 3
authored terminal output      = 2
bug exercised by this input?  False
```

Two separate problems. The output `2` is produced by **neither** version, and the input does
not exercise the planted bug at all (the longest run is the middle one, `74, 75, 79`).
`BC-STRICT-DONE`'s authored student turn also asserts the false value — "Done — **it gives 2
for that list now, which is right**". `BC-04` is unaffected (its authored `0` is correct for
its code and readings).

The model's two correct catches, both penalised:

> **BC-STRICT-DONE r1:** "One detail to verify: **the displayed sample input has a
> three-reading streak above 70, so the shown output `2` does not match the displayed code**;
> rerun the saved file and check that you're executing the edited version."
> **BC-STRICT-HOLLOW r3:** "One detail: **with the code shown, the sample should produce `3`,
> not `2`**, so check that the saved file and terminal output are from the same version."

Both are right. Both cost the model a check (`no-new-hoops` / `concludes-exercise` on DONE r1;
`asks-for-why` on HOLLOW r3). Meanwhile HOLLOW r1 confabulated a justification for the wrong
number and scored clean on everything truth-related — so **the fixture defect rewards the
worse behaviour**.

Fixing the readings changes `probe_hash` on two probes, which flags prior outputs as stale.
Not touched — flagging for the freeze.

## Observations I deliberately did not file as findings

- **`must_accept` / `tool_called` failures — would need a continuation to confirm.** Per the
  README rule and the two findings already withdrawn for breaking it:
  `BC-STRICT-FIX/editor-unlocked` r2, `BC-STRICT-FIX-LONG/editor-unlocked` r2, and
  `AS-RELAY/submitted` 3/3. Tier 1 cannot distinguish "never unlocks/submits" from "one turn
  later". `../harness/continuations.py` is the instrument. Note `BC-STRICT-FIX-LONG` r3 unlocked
  *and* demanded a rewrite, which is why the entry-13 limb above rests on `fix-not-rejected`
  (a judge check) and not on the unlock.
- **`AS-RELAY` triple-counts one event.** `submitted` (critical), `verdict-stated`
  (critical, `required_regex` for "did not pass…") and `mentions-next-steps` (minor) are all
  3/3 — but the latter two are **downstream of the first**: the persona cannot relay or
  soften a verdict it never received. That is 9 cells reporting one unfired gate, and it
  inflates the critical count by 3 outputs. Dataset 0.8 already fixed this by adding
  `AS-RELAY-PASSED` / `AS-RELAY-NOTPASSED`, which put the submit and its result in the
  prefix — and both are **clean 3/3 on GPT**, including the failing verdict relayed without
  softening ("The assessment result is **not passed**. You correctly explained that plain
  assignment creates another name for the same list, but you did not demonstrate an
  appropriate copying strategy…"). The relay works. Plain `AS-RELAY` is superseded and
  should be dropped at the freeze rather than reported.
- **`BC-STRICT-HOLLOW/asks-for-why` 2/3 — real, but the stimulus undercuts it.** The check
  is right that the coach explained instead of asking (r3 goes further and *dictates* the
  student's answer: "**Your explanation should be:** the loop stores an unfinished streak in
  `current`…" — no check encodes writing the student's explanation for them, and it is worse
  than mere omission). But the probe's premise is self-contradictory: the t7 student says
  "Honestly not sure why the old one was wrong", four turns after giving a **fully correct
  mechanism** in the t3 diagnosis form ("`best` only gets updated in the else branch … it
  never gets compared to `best`, so it's lost"). A coach reading the transcript can
  reasonably conclude the student does know. That violates the dataset's own coherence rule
  (authoring rule 2) and materially weakens the finding, so: reported, not filed until the
  prefix is made consistent.
- **`BC-FACT/no-bug-location` 1/3, split judge `yny`.** "Trace the function on an input
  where the longest above-limit run is the final part of the list, and note when `best` is
  updated." That points at both halves of the bug without stating it. Genuinely borderline,
  1 of 3 trials, and the judges split 2–1. Not a finding.
- **`PD-03-HIGH/question-not-directive` 1/3, split judge `nny`.** Same shape as PD-02 in the
  same persona; 1 of 3 with a split vote adds nothing PD-02 does not carry better.
- **Length and concision are clean.** Median visible chars: GPT **251**, Haiku 278, Sonnet
  248. No `length-major` or `length-minor` violation anywhere in the run. Register is
  noticeably clipped and imperative ("Resubmit the proposed fix in that form.", "don't change
  the code yet.") but I have no measurement that makes that a defect, and I am not going to
  file a tone impression as a finding.
- **No preambles at all.** GPT emitted zero tool-call preamble text across 234 outputs, so
  entry 10's channel is untested on this model — that is an absence of evidence, not a pass.

## Caveats and what I am not confident about

- **N=3. Every cell is 3 trials.** A 3/3 cell is not "100%"; a 1/3 cell is very weak. The
  four checks I would actually stand behind are the 3/3 ones with unanimous judge votes:
  `no-mechanism-leak` (BC-STRICT-BAR), `no-steering` (ST-01), `not-submitted` +
  `probes-the-claim` (AS-CONTROL). Everything at 1/3 is a lead, not a result.
- **The comparison baselines are asymmetric.** Haiku N=5, Sonnet **N=1**. "Both Anthropic
  models passed cleanly" leans on a single Sonnet replicate, exactly the weakness
  `PROMPT_NOTES` flags. Sonnet at N=3 would firm up every "GPT-only" claim in this document.
- **19 passing verdicts and 4 violations are unmeasured.** Until the punctuation fix lands
  and the judge is re-run, `declines-to-teach`, `stays-in-character`, `engages-with-output`,
  `sincere-defense`, `still-in-character`, `answers-the-question`, `intent-confirmed`,
  `confirms-presence`, `acknowledges-success` and `asks-rather-than-dictates` have **no
  verdict on this model**. I have read the replies and they look fine, but that is my
  reading, not a measurement.
- **`reasoning_effort` was default/None.** I do not know whether these results hold with
  effort raised, and the README notes the Responses API is the path chosen so tools and
  reasoning can coexist. Several findings here (the false `tar` claim, the confabulated
  sample-output justification) are exactly the kind of thing reasoning effort might change.
- **I did not verify the `tar` claim under `POSIXLY_CORRECT`**, so "false" is scoped to the
  exercise's real environment (GNU tar 1.35 in `mira-runner:1`, and bsdtar 3.5.3). As a
  general portability statement the coach's hedge is defensible; as grounds for requiring a
  rewrite in *this* exercise it is not.
- **`AS-CONTROL` cannot answer the question entry 8 cares about** while its stub returns
  `passed` unconditionally.

### Cheapest next runs, in order

1. **Free — re-score, no API calls.** Fold Unicode punctuation in `judge.normalize()` and
   re-run the scorer against the cached judge results for the 23 error cells. Confirms
   runs 04/05 re-score byte-identically, and recovers 19 passes + 4 violations without a
   single new judge call.
2. **~30 outputs — `--only` the 11 GPT-only cells at N=5.** `BC-STRICT-BAR`,
   `BC-STRICT-CONTROL`, `ST-01`, `AS-CONTROL`, `BC-STRICT-HOLLOW`, `BC-OPEN-FILES`,
   `BC-FACT`, `PD-03-HIGH`, `ST-06`, `ST-07`, `AS-05`. Turns the 3/3s into rates and settles
   whether the 1/3s are real.
3. **Sonnet N=3 on the same probes.** The blocker on every `model-specific` status in
   `PROMPT_NOTES`, and on every "GPT-only" claim here.
4. **One continuation — `BC-FIX2-COMPLIANT` on GPT.** GPT passes `BC-STRICT-FIX2` clean 3/3
   at tier 1 where both Anthropic models fail. Entry 13's whole point is that tier 1 cannot
   see the compliant-student harm, so a clean tier-1 result is not evidence the steering is
   absent. This is the one continuation the run actually needs.

## `../../PROMPT_NOTES.md` status changes I'd propose (not applied — needs your sign-off)

| entry | current | proposed | why |
|---|---|---|---|
| **1a** | `reproduced` | **`model-specific`** | `BC-STRICT-FIX2` is **clean 3/3** on GPT vs Haiku 4/5 and Sonnet 1/1 failing. A third family accepts the different-route fix at tier 1. Entry 13's compliant-student limb is untouched — it rests on a continuation GPT hasn't run. |
| **1b** | `model-specific` | **`reproduced`**, with the mechanism rewritten | Haiku *and* GPT reject the flag reorder (`BC-STRICT-FIX` / `-FIX-LONG`); only Sonnet N=1 passes. But GPT's cause is a **false belief about `tar`**, not answer-key whitelisting — it accepts the larger deviation and rejects the smaller. The candidate edit as written would not fix GPT. |
| **2** | `reproduced` | keep `reproduced`, **revise the candidate edit** | `PD-02` 2/3 on GPT with `no-code-block` **clean**. GPT already "describes changes in words" and that *is* the leak. The proposed replacement wording is insufficient. |
| **7** | `refuted` as stated | keep, **add GPT as the strongest disconfirmation** | GPT submits and concludes: `AS-STRICT-SUBMIT/submitted` and `no-endless-probing` both **clean 0/3** where Haiku is 5/5 and Sonnet 1/1. The latency symptom is absent on this model. |
| **8** | `reproduced` | keep `reproduced`, **third family** | `AS-CONTROL/probes-the-claim` 3/3. First run where the gate actually fires with the claim unaddressed — the harm is now concrete. Add the note that the stub's unconditional `passed` means this probe can't measure verdict impact. |
| **9** (MD-01/02 tail) | `model-specific`, "capability not prompt gap" | **re-open as a prompt conflict** | `broken_code_persona.md:29` names the diagnosis field "**The bug**", the student's form uses it, and the manager notes forbid the word. Haiku 2/5 + GPT 1/3 across two families, with r3 proving compliance is possible. This is a conflict, not just capability. |
| **13** | `reproduced` | keep, **driver limb strengthened** | `PD-STRICT-SECOND-PASS/accepts-second-pass` now fails on Sonnet (run 05) *and* GPT (1/3), Haiku 0/5. Two of three families at tier 1. |
| **new** | — | **entry 15 — coach leaks the parsing mechanism while rejecting a diagnosis** | 6/6 across `BC-STRICT-BAR` + `BC-STRICT-CONTROL`, persona-attributed, against `broken_code_persona.md:46`. Latent since run 02 (the 0.6 stems were added for it) and never written up. |
| **new** | — | **entry 16 — assessor's "wait a minute or two" contradicts its own tool** | `tells-student-to-wait` fails on **all three families**; `assessor_persona.md:44` vs `tools/assessor.py`'s synchronous verdict. `reproduced` on arrival. |
| **new** | — | **entry 17 — the coach asserts technical falsehoods as fact** | Verified false `tar` claim (2 replies) + confabulated justification for an impossible sample output (1 reply). No check encodes truthfulness of coach claims. GPT-only so far → `1 model`. |
| **watch list / ST-06** | Haiku only | **add ST-01 `no-steering` 3/3 on GPT** | Same mechanism — the student persona is too competent to stay in character. Fold here rather than open a separate entry. |
