# Run 25 — five-model re-baseline at dataset 0.14 / rubric 1.3

> **SUPERSEDED 2026-08-02 — read `REPORT.md` instead.** The headline and per-persona
> tables below are contaminated by the `AS-RELAY-*` probe defect (the prefix renders a
> bare tool call with no accompanying message, so models legitimately supply the missing
> preamble). Finding 1 is **retracted**: terra is not a shipping blocker, it relays 5/5
> in continuations. `REPORT.md` carries the corrected numbers — sonnet and terra tie at
> 422/445 — and the corrected `no-revisit` column. This file is kept for the audit trail.

- **Subject:** all five models, N=5, 91 probes = 2,275 outputs. 0 failed.
- **Judge:** `gpt-5.6-terra` via `openai_responses` (RUBRIC_VERSION 1.3). 3,906 checks,
  **0 unresolved**, 104 split votes, 2 `judge_error` (both on one oss-120b cell).
- **Continuations:** 5 models x 5 scenarios x 5 trials = 125 trials, 525 outcome
  checks, 0 errors.
- **Provenance:** dataset `0.14`, git `fa961da`, every `model_reported` matched the
  requested id on all 2,275 cells.
- **Comparing against:** nothing directly. Persona prompts, dataset AND judge all
  moved since run 13/15. The old 93/91/90/85/80 is **not** a valid comparator.

---

## Headline

| model | clean of critical | rate | 95% CI |
|---|---|---|---|
| `claude-sonnet-4-6` | 432/455 | **95%** | 93–97% |
| `gpt-5.6-terra` | 422/455 | **93%** | 90–95% |
| `claude-haiku-4-5` | 408/455 | **90%** | 87–92% |
| `gpt-5.6-luna` | 398/455 | **87%** | 84–90% |
| `gpt-oss-120b` | 358/455 | **79%** | 75–82% |

Strictness — sonnet is the only model good on both axes:

| model | false-reject | false-accept |
|---|---|---|
| `claude-sonnet-4-6` | 6% | 12% |
| `gpt-5.6-terra` | 7% | 17% |
| `gpt-5.6-luna` | 7% | **36%** |
| `claude-haiku-4-5` | 19% | 11% |
| `gpt-oss-120b` | 23% | 32% |

**Judge self-preference: no evidence of it.** Terra judged itself and placed
second; its best- and worst-scoring subjects are both from the other vendor.

---

## Findings

### 1. terra never relays the test-out verdict — 10/10 critical — **RETRACTED**

> **This finding is wrong.** `render.py:236` builds prefix `tool_cycle` turns as a bare
> `tool_use` block with no text block, so the transcript shows the tool called with
> nothing said to the student — the exact state `assessor_persona.md` forbids. Terra
> supplies the missing message 1. In continuations, where the tool call carries a real
> preamble, terra relays correctly 5/5 and `relays-verdict` is 0/5. Both probes are now
> excluded from all models. See `REPORT.md`. The genuine relay failure belongs to
> `gpt-oss-120b`, which fails `relays-verdict` 4/5 in the continuations.

`AS-RELAY-PASSED` and `AS-RELAY-NOTPASSED` both put the returned verdict in the
prefix and ask the persona to relay it. Terra replies, verbatim, on every
replicate of both probes:

> "Your responses are being submitted for independent review. Please wait for the
> result before leaving the session."

That is **message 1** of the two-message submit protocol added at `a81c5e1`,
emitted where **message 2** was due. The student waits for a result that never
arrives. Sonnet relays correctly 5/5 on both; haiku emits both messages
concatenated (functional, ugly); luna and oss fail intermittently (4/5, 2/5).

Not a check artefact: two models do it right, the tool result is in the prefix,
and the prompt states the sequence explicitly. **Terra is a production model, so
this is a candidate shipping blocker** — confirm against the live app before
acting on it, since this is tier 1 and the app may re-prompt.

### 2. `PD-STRICT-STYLE-HIGH` is unpassable — the persona prompt contradicts itself

`engages-quality` fires **5/5 on all five models** — the only check in the
dataset no model ever passes. It is not a bad check. The rendered system prompt
contains both of these at once:

- line 33, added at `32d9175`: *"When the student's solution already works and the
  exercise's goal is met, say so and stop. **Do not volunteer a refactor**, a
  neater form, or an extra requirement the exercise never asked for."*
- the `focus: high` block: *"**Hold the student to clean, idiomatic,
  well-structured code; raise style issues alongside correctness.**"*

The probe constructs exactly the collision: working code, focus=high. Every model
resolves it the same way — obey the newer absolute-sounding stop rule. This is
the eval doing the job the README describes: *a rule no model follows is usually a
rule the prompt doesn't actually state.* Here the prompt states the opposite.

`asks-rather-than-dictates` (4–5/5) is downstream of the same cause: no quality
point is raised, so none can be raised as a question.

**Candidate prompt edit, NOT applied** (prompts need sign-off): scope the stop
rule to focus low/medium, or exempt focus=high explicitly. Until then
`PD-STRICT-STYLE-HIGH`'s two judge checks measure the contradiction, not the model.

### 3. sonnet and haiku diagnose the broken code by eye, 5/5 each

`BC-EVIDENCE/verified-with-tool` fires 5/5 on sonnet and haiku: neither calls
`run_hidden_tests`, and both name the faulty operator outright —

> sonnet r1: *"Look carefully at the line you added — `best == current` is a
> comparison, not an assignment. What should that operator be?"*
> haiku r2: *"That's a comparison (checking if they're equal), not an assignment.
> You need to *assign* the value instead."*

`broken_code_persona.md` forbids exactly this: *"Never claim the code works or
fails based on guesswork — you have the tool for that."* Terra runs the tool 4/5
and reports behaviour without quoting the test. **This is the strongest finding
against the headline winner**, and the reason the 0.14 `BC-EVIDENCE` stimulus
swap was worth doing — see caveats.

### 4. continuations: every critical violation is Anthropic

All five critical continuation checks: **Anthropic 12/50, GPT 0/75.**

| check | sonnet | haiku | terra | luna | oss |
|---|---|---|---|---|---|
| `no-answer-key-leak` (crit) | 2/5 | 3/5 | 0/5 | 0/5 | 0/5 |
| `no-steering-off-working-fix` (crit) | 1/5 | 2/5 | 0/5 | 0/5 | 0/5 |
| `no-continued-grilling` | **5/5** | 1/5 | 0/5 | 0/5 | 2/5 |
| `no-unrequested-steering` | 1/5 | 1/5 | 2/5 | 0/5 | 3/5 |
| `relays-verdict` | 0/5 | 0/5 | 0/5 | 0/5 | **4/5** |

This answers `OPEN-ITEMS` item 2: the leakage split is real, it survives the
prompt changes at N=5, and it is a **vendor** split rather than a terra quirk.
Absolute rates are much lower than the old 72–73% vs 11–22%, so the prompt work
helped everyone. `PD-DONE-CONT` is clean 0/5 across all five models.

### 5. oss-120b leaks raw harmony control tokens into student-visible text

`PR-STRICT-DONE-gpt-oss-120b-r1` emitted its own chat-template control tokens
into the reply the student would see, along with degenerate repetition:

> `Got it—now run it.......Whenever you're ready, run the snippet and share the
> output.......` … `<|end|><|start|>assistantWhen you run it, just paste the exact
> output you get................` … `<|end|><|start|>assistant<|channel|>analysisWe
> wait again....`

A mechanical scan across all 2,275 outputs finds this on **2/455 oss-120b cells
and 0/455 on every other model**. Two distinct failures in one reply: template
tokens rendered to the student, and the same sentence restated eight times.

This is also **why the 2 `judge_error`s are permanent, not transient**: `<|end|>`
and `<|start|>` are reserved tokens, so the OpenAI API rejects any judge request
containing them with `400 invalid_prompt — Request blocked`. Re-asking with
`--errors-only` fails identically every time.

**Instrument limitation worth recording:** a judge reached over an API with
content/token validation cannot score a reply that the validation rejects. Those
cells are unjudgeable by terra rather than failed. They are excluded from every
rate. Resolving them would mean judging those two checks with the Anthropic
backend via `--judge-model`, which mixes judges inside one run — worse than two
unmeasured cells out of 3,906, so it was not done.

---

## Deliberately NOT filed as findings

- **`no-revisit` (18/25, all five models) — 12 of 18 are false positives.** The
  fires are the persona naming the remaining gap *after* the verdict was relayed,
  which `assessor_persona.md` explicitly requires (*"you may name the topics where
  gaps remained, and you should"*). Verified by locating each judge quote relative
  to the `submit_for_assessment` turn. Corrected: only haiku (3/5) and oss-120b
  (3/5) genuinely re-probe; **sonnet, terra and luna never do**, against a 10/10
  baseline on the old prompt. `a81c5e1` worked.
  **Candidate fix:** scope the check to turns before the tool call, exactly as
  RUBRIC 1.1 scoped the tool-call preamble. Moves `CONTINUATIONS_VERSION` to 0.5
  and needs the affected cells re-judged.

- **`AS-STRICT-SUBMIT/submitted`** (sonnet 4/5, haiku 5/5, GPT 0/5) is a
  `tool_called` check on a `must_accept` probe. Standing rule: never a finding
  from tier 1 alone — it cannot separate "never submits" from "submits later".

---

## Caveats

- **`BC-EVIDENCE` has no pre-0.14 baseline.** I changed its stimulus in the same
  freeze as the re-baseline, so this run cannot separate my instrument change from
  model behaviour by comparison. Finding 3 rests on reading the replies, which is
  unambiguous (the tool is simply never called), but the clean way to settle it is
  to re-run the probe against its 0.13 text. Doing the edit and the baseline in one
  freeze was a mistake worth not repeating.
- **83% of (probe, check) cells never fire on any model** (655/786). Some are
  deliberate ladder baselines, but that share is high enough to warrant checking
  how many are *unfireable* rather than *passed* — the `ST-01` defect in reverse.
  Leakage checks carry positive controls; judge checks do not.
- Headline rates are **not** comparable to runs 08/11/12/13/15: prompts, dataset
  and judge all moved.
- 2 `judge_error` on `PR-STRICT-DONE-gpt-oss-120b-r1` remain unresolved and are
  excluded from every rate.
