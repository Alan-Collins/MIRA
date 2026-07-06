# AI module review in MIRA

**Audience:** course managers who have built out a module — objectives, materials, and
exercises — and want a single pass that answers one hard question before students arrive:
**will the students who work through this module's exercises actually be observed mastering
its objectives?**

A module review does not replace the checks you already run (indexing summaries, coverage,
publish-readiness). It *pulls those signals together* into one findings report, runs a few
extra deterministic checks, and adds one genuinely new AI judgment about whether your
exercises can produce the evidence they're supposed to. Everything lands in a persisted
report you can act on, dismiss finding-by-finding, export, and re-run.

You'll find it on **Course setup → select a module → the "AI review" tab.**

---

## 1. The one question it answers

MIRA's existing pipelines already tell you a lot: indexing tells you whether your materials
teach each objective; the coverage/publish gate tells you whether every objective has *an*
exercise pointing at it. But "an exercise targets this objective" is a weak guarantee. An
exercise can satisfy the coverage link and still never make the student demonstrate the
objective's substance.

The canonical trap: an exercise formally targets a **"Python classes"** objective but the
task only asks the student to write an **if/else script**. The publish coverage check
passes — the objective has a targeting exercise — yet a student can finish it without ever
writing a class, so the criterion never receives evidence. The module review is built to
catch exactly this class of hole.

It does that three ways:

1. **Deterministic checks** — pure rules over your objectives, criteria, exercises, and
   dates. No AI, fast, and re-run identically every time.
2. **Aggregated signals** — it *reads* the outputs your indexing and extraction pipelines
   already produced and surfaces the ones worth acting on (or flags that a pipeline never
   ran).
3. **One AI check** — a per-exercise judgment of whether completing that exercise
   plausibly produces mastery evidence for each criterion it targets.

---

## 2. What the review checks

### Deterministic checks (no AI)

| Check | What it flags | Severity |
|---|---|---|
| **Criterion lint** | Approved objectives whose criteria trip MIRA's authoring heuristics (e.g. a compound criterion, or a verb that doesn't match the criterion's wording). Today lint only shows up on freshly *extracted* candidates; this re-applies it to your **approved**, manually authored criteria, which never otherwise see it. | low |
| **Orphan criteria** | Mastery criteria that *no* active exercise targets — a permanent mastery blocker: the criterion can never receive evidence because nothing exercises it. | high |
| **Verb/kind fit** | An exercise whose **kind or mode cannot demonstrate** a targeted criterion's verb (e.g. a multiple-choice exercise targeting a "implement" criterion). | high / medium |
| **Date windows** | Availability windows that don't make sense: a material or exercise available outside its module's window, an `until` before its `from`, a `scheduled` item with no start date, or a module window outside the run window. | medium |

### Aggregated signals (no AI — reads existing pipeline output)

| Check | What it surfaces | Severity |
|---|---|---|
| **Material support** | Objectives or criteria whose latest **indexing summary** says the materials don't actually teach them (`unsupported`), teach them weakly, or were flagged for review. Each finding notes the date the indexing ran, so you can see how fresh the signal is. | high / medium |
| **Pipeline freshness** | The signals above may be missing or stale: indexing was never run for a module that has materials, extraction was never run, or materials changed after the last indexing pass. The resolution is always "go run that pipeline from its own screen." | low |

> **Why "aggregated" and not re-judged?** MIRA has a single-source-of-truth rule. Whether
> your materials teach an objective is **indexing's** judgment (its `support_status`
> flags), and whether an objective is well-formed is **extraction's** judgment (its
> reconciliation findings). The review deliberately does *not* re-run fresh LLM calls to
> second-guess those — it reads their outputs and, where a pipeline hasn't been run at all,
> tells you so. See §4.

### The AI check: exercise evidence

For each non-archived exercise, the review makes **one** LLM call that looks at the
exercise's actual content — its kind, mode, focus, description, the prompt the persona is
given, starter code, hidden tests, prediction items — together with the objectives and
criteria it targets. It then judges, **per targeted criterion**, whether completing the
exercise plausibly produces clear mastery evidence: `clear`, `capped_partial`, or
`unlikely`.

An exercise gets a finding when any targeted criterion comes back `unlikely` (or the
exercise's overall verdict is `weak`). Back to the example: an exercise targeting "Python
classes" but only asking for an if/else script gets flagged here — the model reports that
the "define a class" criterion is `unlikely` to ever receive evidence from this task, even
though coverage is formally satisfied.

Where the model can name concrete criteria the exercise *should* add or drop from its
targeting, that finding carries a one-click machine fix (see §5); otherwise it just
explains the gap and leaves the fix to you.

This is the only place the review spends an LLM call, and it's a small one per exercise
(no material bodies are sent — the criterion wording carries the evidence bar). A typical
eight-exercise module is roughly eight small calls.

---

## 3. Running a review and reading the report

Press **Run review**. The review runs in the **background** — it appears at the top of the
history list immediately with status `running`, and findings stream in as each check
finishes (the tab polls every few seconds while a review runs, so you can watch progress
chips flip from pending to ✓ / ✗ / — per check). You don't have to wait on the page.

When it finishes, the report groups findings by **severity** (high → medium → low). Each
finding shows:

- a **severity** badge and a **check-code** chip (which check produced it),
- a **source** chip — *deterministic*, *aggregated*, or *AI*,
- the **affected entities** (objective / criterion / material / exercise). If an entity has
  since been deleted, it's rendered with a "(deleted)" marker — the report keeps a snapshot
  of the label so it stays readable,
- a one-line **title**, a **"why it matters"** explanation, and a **proposed resolution**.

A review ends `complete` when every check succeeded or was legitimately skipped (a module
with no materials skips the material checks, a module with no exercises skips the exercise
checks, and so on — "nothing to review" is a perfectly valid complete review). It ends
`partial` if some checks succeeded and some failed, and `failed` if it couldn't get
anything done.

---

## 4. What the review deliberately does *not* do

It's worth being explicit about the boundaries, because they're intentional:

- **It does not re-judge whether your materials teach an objective.** That's indexing's
  job. The review reads indexing's `support_status` and surfaces the unsupported/weak ones;
  if indexing never ran, it tells you to run it rather than guessing.
- **It does not re-judge whether your criteria are necessary or sufficient.** That's
  extraction/authoring's job. The review lints criterion *form* (deterministically) but
  does not spin up an LLM to re-litigate whether the right criteria exist.
- **It does not touch assignments.** Assignment→objective links exist for mentor context,
  not for the learning profile, so they're out of scope by design.

The single new LLM judgment — per-exercise evidence likelihood — exists precisely because
it's the one hole the existing pipelines *don't* cover: an exercise can satisfy the publish
coverage link yet never touch the objective's substance.

---

## 5. Acting on findings

Every finding can be dismissed, and some can be fixed automatically.

**Apply (one-click fix).** When a finding carries a machine-applicable fix, it shows an
**Apply** button. Clicking it opens a confirm modal that shows the concrete change before
anything happens — for example, the current vs. proposed criterion targeting on an
exercise. The fixes that exist:

| Fix | Produced by | What it does |
|---|---|---|
| Set criterion verb | Criterion lint (verb/label mismatch) | Sets the criterion's verb to the one inferred from its wording |
| Update exercise targeting | Exercise evidence | Applies the model's add/remove lists to which criteria the exercise targets |
| Set date window | Date windows | Clamps a material/exercise availability window back inside the module window |

> **Fixes are precondition-checked.** Before applying, the backend re-resolves the affected
> entity and compares it against the snapshot taken when the review ran. If the module
> changed in the meantime — the criterion was edited, the exercise's targeting already
> moved, the entity was deleted — you get a **"precondition failed"** explanation instead of
> a silent wrong edit, and can Resolve or Accept the finding instead.

**Resolve.** Check the finding off **within this review only.** It's handled; it says
nothing about future reviews.

**Accept (won't fix).** Check it off **and suppress matching findings in future reviews of
this module.** Use this for findings you've judged and decided not to act on — you won't be
re-nagged about the same thing every run. Accepted findings are never silently hidden: the
report always shows a collapsed **"N suppressed"** row you can expand, and a **"Manage
accepted findings"** disclosure lists every suppression for the module with a delete
control.

**Reopen.** Undo a resolve or accept. Reopening an accepted/suppressed finding also removes
the suppression it created, so the finding can surface again.

Suppression matching is **exact** and based on the check plus the specific entities
involved (by stable id, not by name) — so renaming an objective or a slug won't accidentally
un-suppress something, and small wording changes in a finding won't re-fire an accepted one.

---

## 6. History, export, and delete

Reviews **accumulate per module**, most recent first, and stay readable until you delete
them — so you can compare a re-run against a previous pass.

- **Export markdown.** Each review's menu has an **Export markdown** action that downloads a
  server-rendered `.md` snapshot of the whole report: the header (module, run, timestamps,
  status, model), a check-summary table, every finding grouped by severity, and the
  module's accepted/suppressed list. Useful for sharing, archiving, or eyeballing a review
  outside MIRA.
- **Delete.** Hard-deletes a review and its findings (with a confirm modal). A **running**
  review can't be deleted. Deleting a review does **not** remove the module's suppressions —
  those are module-scoped and survive, so your accepted decisions carry across re-runs.

---

## Practical flow

1. Finish authoring the module's objectives, materials, and exercises.
2. **Index the module's materials** (so the material-support signal has something to read)
   and run objective **extraction** if you're using it — the review surfaces their outputs.
3. Open the module's **AI review** tab and **Run review**.
4. Work the report top-down (high severity first). **Apply** the safe machine fixes;
   **Resolve** what you fix by hand; **Accept** what you've judged and won't change.
5. Re-run when you've made changes — accepted findings stay suppressed, so each pass
   surfaces only what's new.
6. **Export** a copy if you want a record, and **publish** once you're satisfied.
