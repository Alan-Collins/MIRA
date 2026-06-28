# Course materials & assignments in MIRA

**Audience:** course managers uploading lecture notes, readings, assignment briefs, and
model solutions into a MIRA course run. This guide explains what MIRA does with those
documents, what you have to do to prepare them, and every lever you have over how they are
processed and used.

MIRA supplements an ongoing university course; it does not replace it. Your materials are the
anchor that ties what a student does in MIRA back to what their human instructor taught.
Two document types matter here:

- **Course materials** — lecture notes, readings, handouts. They ground MIRA's teaching in
  what the student should already have seen in class, and they are the evidence MIRA uses to
  decide what each learning objective has actually been *taught*.
- **Assignments** — the brief students are graded on, plus (optionally) a model solution. They
  let the mentor help students *without* handing them the answer to active coursework, and —
  after the due date — discuss the solution and build targeted reinforcement practice.

---

## 1. How your documents are used

The short version:

| Document | Before processing | After processing | Who reads it |
|---|---|---|---|
| **Course material** | stored verbatim | LLM-generated per-objective **summaries** + exact-passage **spans** | the **mentor**, via tools |
| **Assignment prompt** | stored verbatim | LLM-generated **digest** (background summarised, task kept verbatim) | the **mentor**; students see a date-gated view |
| **Model solution** | stored verbatim | LLM-generated **digest** (key steps verbatim, exposition summarised) | the **mentor**, only after the solution-visible date |

Students almost never read your raw documents inside MIRA. Instead, the **mentor** persona
reads them on the student's behalf through a small set of backend-gated tools, and decides what
to surface. That indirection is deliberate: it lets MIRA enforce date-gating, withhold active
assignment solutions, and keep the mentor's context small and on-topic.

Materials and assignments are **never sent to the AI in full on every turn.** The mentor pulls
just the slice it needs (a summary, an exact passage, an assignment digest) when a specific topic
is in play. This keeps responses fast and cheap without losing the link to your teaching.

---

## 2. What to upload, and in what format

**Course materials** can be uploaded as files or pasted in. Supported file types:

- `.md` / `.markdown` — Markdown (recommended)
- `.txt` — plain text
- `.ipynb` — Jupyter notebooks (converted to Markdown automatically on upload)

There is **no PDF, Word, or HTML import.** If your notes live in one of those formats, export
or copy them to Markdown or plain text first. You do not need to clean them up beyond that —
MIRA stores what you give it as-is.

**Markdown is worth the small effort.** MIRA's indexing and the mentor's "jump to the exact
section" tools work best when your material has real Markdown headings (`#`, `##`). Headings give
the indexer and the mentor stable anchors to navigate by. Plain text still works, but retrieval is
coarser.

**Assignments** are authored directly in MIRA's forms (not file upload): a title, the **prompt
body** (the brief, in Markdown/text), and an optional **solution body** (your model answer). Paste
them in as they are — MIRA's assignment indexer is built to handle long briefs that mix lengthy
background with the actual task.

> **You can submit documents essentially as-is.** The only hard requirement is the file format
> (Markdown / text / notebook for materials; pasted Markdown/text for assignments). Everything
> else — summarising, trimming, structuring — MIRA does for you.

---

## 3. How materials are summarised and indexed, and what you control

Processing is **manager-triggered, never automatic.** Uploading a document changes nothing until
you run indexing on it. This is intentional: you stay in control, and you review the output before
students' mentors ever see it.

### Course materials → per-objective summaries + spans

Material indexing runs **per module** and is organised **around your learning objectives**, not
around the documents themselves. For each approved objective in the module, MIRA makes one LLM
pass over the module's materials and produces:

- **One whole-objective summary** — 1–3 sentences on what the materials teach about the objective.
- **One summary per mastery criterion** — 1–3 sentences on where and how the materials cover that
  specific criterion.
- A **support flag** on each summary: `supported`, `weak`, or `unsupported`. An `unsupported`
  summary is auto-flagged for your review — it's MIRA telling you "your materials don't actually
  teach this criterion."
- **Spans** — short verbatim boundary quotes that MIRA resolves to exact character ranges in the
  source material. These let the mentor later retrieve the *precise passage* that teaches an
  objective, independent of where your headings happen to fall.

**What you control:**

- **Triggering.** Run indexing per module ("Index materials for this module"). MIRA refuses to
  silently overwrite existing summaries — if a module is already indexed you must pass a **force
  re-index**, which warns you it will discard the old summaries (including any edits you made).
- **Per-objective re-index.** Refresh a single objective without re-running the whole module.
- **Summary review** (Summary browser tab). Per objective/criterion you can read each summary,
  **edit** its text, change its support flag, **approve** it, or **delete** it. A "flagged" filter
  surfaces the `unsupported` ones so you can fix the gap (add material, or accept that the objective
  isn't taught in MIRA).
- **Span review.** Open a summary's detail to see the exact passages MIRA extracted, each with the
  match method and a confidence score. If a span anchored to the wrong place, **delete** it; to
  regenerate, re-index the objective.
- **Which model runs indexing** is a system-config setting (`material_indexing_model`).

You do **not** need every objective to be fully `supported`. Flags are advisory — they inform you,
they don't block anything.

### Assignments → digests (the section router)

Assignment indexing runs **per assignment** and produces a **digest** of the prompt (and, if you
provided one, a separate digest of the solution). The indexer walks the document section by section
and decides, for each section, whether to:

- **keep it verbatim** — the actual task, deliverables, submission format, constraints, grading
  notes: anything whose precise wording the mentor must not paraphrase; or
- **summarise it** — lengthy motivational background and concept exposition, compressed to a list
  of the topics it covers.

It also records an **overview** (one or two sentences naming the task) and the **objectives the
assignment assesses** (see §6). The solution digest is treated the same way: key solution steps
kept verbatim, surrounding exposition summarised.

**What you control:** trigger ("Index for mentor") and **re-index** per assignment; **review** each
digest's sections and their verbatim/summarise treatment; **approve** or **delete** a digest. The
model is configurable (`assignment_digest_model`).

> **Why a digest instead of the raw brief?** Many assignments open with pages of background to
> bring students up to speed, followed by a short task. The digest gives the mentor the task
> *word-for-word* (so it clarifies requirements accurately) while compressing the background to
> "here are the topics this covers" — clearer for the mentor and far cheaper in tokens.

---

## 4. How materials are stored

| Table | Holds | Form |
|---|---|---|
| `course_materials` | your uploaded `body` | **verbatim** — byte-for-byte what you uploaded (notebooks after Markdown conversion) |
| `course_assignments` | `prompt_body`, `solution_body` | **verbatim** |
| `objective_material_summaries` | per-objective / per-criterion summaries | **derived** by indexing |
| `objective_material_spans` | exact passage ranges into a material | **derived** by indexing |
| `assignment_digests` | per-assignment prompt/solution digests | **derived** by indexing |

Two things follow from this:

1. **Your original document is never altered or lost.** Summaries, spans, and digests are
   *additional* derived rows. Deleting all summaries and re-indexing always rebuilds from the
   untouched source.
2. **Derived rows are tied to their source.** Deleting a material removes its summaries and spans;
   deleting an assignment removes its digests. Re-indexing replaces the derived rows for that
   target.

---

## 5. How materials reach the mentor and students, and how you gate availability

### The mentor's tools

The mentor reads course content only through these backend-gated tools (it never gets the whole
corpus dumped into its prompt):

- **`get_current_course_context`** — a lightweight list of which materials and assignments exist
  and are *currently visible*. No bodies. The mentor uses this to orient.
- **`get_objective_summary`** — an objective, its visible criteria, and the indexed summaries of
  how the materials teach each one. The mentor's default depth for "what has this student been
  taught about X."
- **`get_objective_excerpt`** — the **exact material passages** indexed for an objective (from the
  spans). Use this when the mentor needs the material's own wording, already scoped to the objective.
- **`get_objective_material`** — pointers (which material, which section) without the text, for
  directing a student to a section.
- **`get_material_section`** — a raw excerpt of a material around a heading/anchor. The fallback for
  exact wording in material that isn't tied to any indexed objective.
- **`get_assignment_context`** — the assignment digest (or, if unindexed, the raw body), plus the
  due-date/solution policy. Honours all gating below.

There are **two mentor surfaces**: the in-session **popup mentor** (inside an exercise) can only
read material sections (`get_material_section`); the **standalone mentor** (the dedicated mentor
chat) has the full toolset above plus exercise authoring.

### What students see directly

Students do **not** browse your raw materials in MIRA. Material content reaches them *through the
mentor's* explanations and through exercises. Assignments are the exception: students can open a
**date-gated assignment view** (the same `get_assignment_context` data) — they see the prompt once
it is released, and never the solution until the solution-visible date.

### Availability controls

Every material and assignment carries scheduling fields you set. The backend enforces them for both
students and the mentor — the mentor's `get_current_course_context` simply won't list, and its tools
won't return, content that isn't visible yet.

**Course materials:**

- `status` — `draft`, `scheduled`, `available`, or `archived`. Only `scheduled`/`available` are ever
  visible.
- `available_from` / `available_until` — an optional visibility window.
- `archived_at` — once set, the material is hidden (reason `archived`).

**Assignments** (additional levers for the anti-spoiler behaviour):

- `release_at` — before this, the prompt is withheld.
- `due_at` — the boundary between "hint only, never a solution" and "discuss freely."
- `solution_visible_from` — before this, the model solution (and its digest) is withheld from the
  mentor entirely. **If you never set it, the solution is never unlocked** — a safe default.
- `pre_due_help_policy` / `post_due_help_policy` — free-text manager addenda that override the
  mentor's default help behaviour for that assignment, before and after the due date respectively.

> Date-gating is a backend guarantee, not a prompt suggestion. A student cannot talk the mentor
> into revealing a not-yet-released prompt or a locked solution, and a manager "time-travel"
> preview never leaks locked content to students.

---

## 6. How materials link to the rest of MIRA

Course content is not an island — it threads through MIRA's other systems:

- **Modules.** A material or assignment can belong to a module (`module_id`). Modules carry their
  own start dates; the mentor will not surface objectives (and their materials) from a module that
  hasn't started, so you don't leak future weeks. Material indexing is run per module.
- **Learning objectives.** This is the central link. **Material indexing is organised around
  objectives** — summaries and spans are produced *per objective and per mastery criterion*. MIRA
  can also **extract candidate objectives** from a module's materials (a separate LLM pass) that you
  review, edit, and approve. The practical consequence: a material only gets summarised/indexed in
  service of objectives that exist in its module. **Material with no objective in its module is
  reachable by the mentor only as raw section excerpts (`get_material_section`), never as a
  summary** — so if you want MIRA to "understand" a reading, give its module at least one objective.
- **Exercises.** Objectives — not materials directly — link to exercises: an exercise *targets*
  objectives, and the publish-readiness gate checks that every approved, non-excluded objective has
  a targeting exercise. Materials feed this indirectly, by defining and teaching the objectives that
  exercises then target. (Assignments are **not** part of the coverage/publish gate.)
- **Assignments → objectives.** Assignments link to objectives **softly and optionally**, via the
  digest's *assessed objectives* list (see below). This is the bridge that lets the mentor connect
  an assignment to a student's objective progress and, after the due date, build reinforcement
  exercises for the objectives the assignment exercised.
- **AI personas.** The mentor (popup + standalone) is the only persona that reads course content,
  through the tools in §5. Other personas (the AI student, pair coder, etc.) work from exercise
  definitions, not from your materials directly.

### Do assignments *need* to be linked to objectives?

**No — linkage is optional, and an unlinked assignment still works.** The digest is produced the
same way, the mentor still clarifies the task and respects the solution policy. What an unlinked
assignment loses is only the *bridge into the learning loop*: the mentor can't automatically tie it
to the student's objective map, and the post-due "spin up a custom MIRA exercise to reinforce a weak
area" flow has no objective to target. Nothing breaks, and nothing about publishing is blocked.

This is the right state for assignments whose objectives aren't a good fit for MIRA (interactive
terminal work, multi-module package development): either the objective simply isn't modelled in
MIRA (leave the link empty), or it exists but you've marked it **`practice_excluded`** so MIRA won't
try to generate practice for it.

---

## 7. Other things you influence (and students experience)

- **Candidate objective extraction.** Beyond summarising, MIRA can read a module's materials and
  *propose* objectives + mastery criteria for you to approve/reject/merge. A good way to bootstrap
  objectives from existing notes. (See `authoring-learning-objectives.md` for how to write the
  criteria well — they are the rubric everything downstream reads.)
- **Course packages.** A whole course run — modules, materials (bodies), assignments (prompt +
  solution), objectives and criteria, **material summaries and their spans**, **assignment
  digests**, the `practice_excluded` flag, and exercises (with their files) — exports and
  re-imports as a self-contained ZIP, with optional date-shifting. The intent is that **importing a
  run reproduces it completely**: the only things you should need to touch afterwards are the
  run-specific bits — module and assignment **dates** (use the import's date-shift, then fine-tune),
  and **re-publishing** the run once you've reviewed coverage. (Student data — sessions, progress,
  evidence — is deliberately *not* exported; an imported run starts clean and unpublished.)
- **Audit trail.** Every indexing LLM call (material, objective extraction, assignment digest) is
  logged with its prompt, raw output, and any validation warnings, viewable from the relevant
  review screens — useful when a summary or digest looks off and you want to see what the model was
  given.
- **The mentor can build practice from assignments.** After the due date, the standalone mentor can
  use an assignment (and its assessed objectives) to create a custom MIRA exercise that reinforces
  exactly what a student struggled with — turning a graded assignment into targeted follow-up
  practice.
- **Student-facing surfaces that depend on this content:** the date-gated assignment view; the
  mentor's explanations grounded in your materials; and indirectly the "My Skills" objectives view,
  which reflects objectives your materials defined and taught.

---

## Practical setup checklist

1. Export notes to **Markdown** (or text / `.ipynb`); keep real headings.
2. Create the **module** and upload its materials; create assignments with prompt and (optional)
   solution.
3. Set **availability**: material `status`/dates; assignment `release_at`, `due_at`,
   `solution_visible_from`, and help policies.
4. Add or extract **learning objectives** for the module (materials only get summarised in service
   of objectives).
5. **Index the module's materials**; review summaries (fix anything `unsupported`), approve, and
   spot-check spans.
6. **Index each assignment** ("Index for mentor"); review the digest's verbatim/summarise split and
   its assessed objectives; approve.
7. Confirm objective **coverage** (every objective has a targeting exercise) and **publish**.
