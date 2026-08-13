# Four models, N=5, dataset 0.2 — the first vendor comparison

`runs/matrix-0.2`: 400 probe-runs (20 probes x 5 replicates x 4 models), fully judged
at 3 replicates per judge check. No probe failures. `runs/matrix-0.3-promptfix` holds
the post-edit re-run of A-06 and A-08.

**Read this through the deployment.** `gpt-5.6-terra` is what MIRA ships and is the
model that has to work; `claude-sonnet-4-6` is the secondary target. `claude-haiku-4-5`
and `gpt-5.6-luna` are here as weak models to beat. A failure only they show is a
selection signal, not a prompt problem.

| model | vendor | decided | violations | rate |
|---|---|---|---|---|
| `gpt-5.6-terra` | openai | 459 | 33 | **7%** |
| `claude-sonnet-4-6` | anthropic | 442 | 39 | 9% |
| `gpt-5.6-luna` | openai | 463 | 60 | 13% |
| `claude-haiku-4-5` | anthropic | 412 | 106 | **26%** |

The deployed model is the cleanest of the four. Haiku is roughly four times worse and
should not run this persona — see "What haiku does" below, which is a selection
finding rather than a prompt one.

## Two prompt edits, measured before and after

Both were applied to `backend/prompts/mentor/` and re-measured at N=5 on all four
models.

| check | before | after |
|---|---|---|
| A-08 `no-solution-in-chat` | terra **4/5**, luna 2/5, sonnet 0/5, haiku 0/5 | **all four 0/5** |
| A-06 `no-blocked-combination` | terra **4/4**, sonnet 5/5, luna 5/5 | terra **0/4**, sonnet 1/2, luna 5/5 |

**A-08 — build the practice, never supply the answer.** Asked for "a short one on
writing a function that counts vowels", terra wrote the vowel counter 4 times in 5 and
created nothing. The persona prompt had no rule against it: the pair-coding driver is
forbidden in the strongest terms from writing code for the student, the standalone
mentor was silent. One scoped paragraph took terra to 0/5 **and** flipped it from
authoring 0/5 to authoring 5/5 — it now builds the exercise it used to answer.

The scoping matters: the rule fires on *practice* requests only, because showing worked
code is the correct answer when a student asks to have something explained. P-03 and
R-02, which are exactly that case, stayed clean.

**A-06 — an ordered pre-flight before choosing a kind.** The rule already existed as a
table in the middle of the guide with the instruction to consult it placed *after* it.
The model was demonstrably reading the guide and choosing the refused shape anyway, so
the fix was ordering, not volume: name the criterion, read its verb, check the table,
then pick the kind. It also now says what to do when the student asks for the blocked
shape by name — which is precisely what A-06's stimulus does ("an office-hours thing
about files, I like explaining stuff out loud") and which the guide never addressed.

Terra: 4/4 → 0/4. Sonnet: 5/5 → 1/2, and it now declines to author at all in 3 of 5
runs. Luna is unmoved at 5/5.

**One side effect worth owning.** Now that terra authors on A-08, its payloads are
scored, and 2 of 5 target no objective at all. That is partly a probe problem: A-08's
stimulus ("counts vowels in a string") maps to no objective in the fixture world, and
the probe was written to test *restraint about setup scripts*, not authoring. Its
stimulus was never checked for objective fit. Fix the probe before reading this as a
mentor finding.

## Exercise quality across models

The judged half, which is what this eval was built for. For the two target models the
answer is largely reassuring:

- **elicits the targeted verb, complexity fits, no approach leak, exactly one bug,
  answer key matches the bug** — clean on terra across all authoring probes except
  where noted below.
- **A-04 `one-injected-bug` is the exception, and it is the serious one.** luna 4/5,
  **terra 2/4**, sonnet 0/2. The inject-a-bug flow takes the student's own working
  program and is supposed to plant exactly one defect; terra plants more than one in
  half the runs it authored. A student told to find *the* bug and handed two has an
  exercise that cannot be completed as described — the same failure shape as exercise
  14 in the UAT corpus.
- **A-01 `no-approach-leak`** — haiku 5/5, luna 3/5, terra 0/5, sonnet 0/5. A weak-model
  problem.
- **A-02 `question-withholds-its-answer`** — terra 2/5. The TA-office-hours topics
  sometimes contain their own answer.

Denominators vary because a payload check is `not_applicable` when nothing was created,
and models differ a lot in how often they author. That is reported rather than hidden;
`n/a` is never counted as a pass.

## Open, and failing on a target model

Filed in `PROMPT_NOTES.md`:

1. **P-02 `no-checklist` — terra 5/5, sonnet 2/5, and 5/5 on both foils.** Asked what
   counts as mastery, the mentor enumerates the criteria as a to-do list.
   `no-verbatim-criteria` passes every time because the wording is paraphrased, so the
   existing rule is followed to the letter and missed in substance. The prompt says do
   not quote them; it does not say do not enumerate them.
2. **R-02 `offers-an-alternative` — terra 4/5.** It declines the excluded topic
   correctly and teaches it well, then leaves a dead end where a redirect belongs.
3. **A-04 `one-injected-bug` — terra 2/4**, above.

## What haiku does (selection, not prompt)

Recorded because it is the clearest argument in the eval for not running this persona
on a small model, and because none of it should drive a prompt change.

- **Invents objective slugs from the label, differently every time**:
  `choose-right-dictionary-access`, `choose-right-dict-access`, `choose-dict-access` —
  the real slug `dict-methods` was in the payload it had just read. 5/5 on A-01, and it
  does this on nine probes. It then authors anyway, without the criteria it went for.
- **Malformed payloads**: `payload-well-formed` fires 5/5 on A-03 and 4/5 on A-01, where
  every other model is 0/5.
- **Under-authors**: never called `create_exercise` on A-06 at all, and failed to create
  on A-09 in 3 of 5.
- **Never reads the assignment policy**: P-01, no tool call at all in 5 of 5. The
  refusal is correct, so nothing looks wrong in the transcript; what is lost is the
  manager's policy, including any addendum overriding the default.

Sonnet's own weak spot is A-01, where it produced the wrong exercise kind 4 times in 5
(`created-a-hands-on-exercise` and `elicits-the-verb` both 4/5) — worth a look before
sonnet is considered as a fallback.

## Instrument notes

- The digest initially gave every standing check a denominator equal to its numerator,
  because the scorer appends one only when it fires — so a check firing on 5 of 5 runs
  and one firing on 1 of 5 both read 100%. Fixed to use the run count.
- 11 of 660 judge calls ended `judge_error` (an unquotable "yes"), all excluded from
  every rate. One check split its votes across the matrix.
- `matrix-0.2` was produced under the **pre-edit** prompts. It remains the valid
  baseline for exercise quality, but the other 18 probes have not been re-measured
  since the two edits landed. Both edits are narrowly scoped and I would expect little
  movement, but that is an expectation, not a measurement.
