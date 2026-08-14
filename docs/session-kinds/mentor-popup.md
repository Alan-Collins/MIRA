# The in-exercise mentor popup ("Ask Mentor")

**Audience:** course managers, and anyone maintaining its code paths. Part of the
[per-kind series](README.md). Like the [standalone mentor chat](mentor-chat.md) this is not an
exercise kind and does not follow the per-kind template — but it is a distinct persona with its
own prompt, its own tool set, and its own evidence rules, and confusing it with the standalone
mentor leads to wrong conclusions about both.

---

## 1. What it is

A side chat opened from inside an exercise, via **Ask Mentor**. It is a child session
(`mentor-*` conv id) carrying a `parent_conv_id` FK back to the exercise session it was opened
from, and it is scoped to that exercise: quick clarification, not a debrief.

Three things it can see that the standalone mentor cannot:

- **The parent exercise's context** — description, targeted objectives, and their criteria.
- **The student's live editor buffer**, captured the moment the chat opened. This may include
  edits they have not run or sent to their exercise partner. An empty `<current_code/>` means
  the parent session has no editor, or the buffer was empty.
- **The parent transcript so far.**

It also receives the student's current learning brief, and the active-assignment block when one
applies — the same context parts the standalone mentor gets.

One thing it does **not** receive: the selected mentor personality. The popup prompt has no
`{personality_description}` placeholder, so it speaks in MIRA's own neutral voice rather than as
Dr. Avery or Professor Whitfield. (The student-facing help page describes it as "the same
advisor, same personality prompt"; that is not what the code does.)

## 2. What it is for

Every exercise kind in MIRA is built on a refusal. The office-hours persona will not explain,
the prediction coach will not confirm, the debugging coach will not say where the bug is, the
pair partner will not write the code. Those refusals produce the evidence, and they are only
defensible if a student who is genuinely blocked has an exit.

The popup is that exit, deliberately made **narrow and short**. Its prompt is explicit that
most successful popup conversations are one or two turns, and that the goal is to get the
student unstuck and back to the parent exercise.

The design question it answers is: *how do you let a student get help without letting them get
the answer?* Two mechanisms, and they work together.

### The help policy separates difficulty from load

Not all confusion is pedagogically useful. The prompt splits it by scope:

| Scope | Policy |
|---|---|
| A **targeted objective** of the exercise | **Socratic only.** Ask what they have tried, point at the relevant material section, never write the answer. |
| Adjacent or prerequisite knowledge | Free help — this is not what the exercise is testing. |
| Syntax, environment, language quirks, course logistics | Free help. Extraneous load, not desirable difficulty. |
| An active assignment (`<active_assignment>` block) | The pre-/post-due policy in that block takes precedence; never a runnable solution before the due date. Any `<manager_addendum>` is authoritative instructor policy. |

The distinction is the standard one between *desirable difficulty* (struggle that builds the
thing being learned) and *extraneous load* (struggle that just burns time). A student stuck on
a missing colon is not learning about recursion by staying stuck.

### Getting help is recorded as getting help

Anything demonstrated under the popup mentor's assistance is tagged and capped. §4 gives the
mechanism. The important design consequence: because assistance is *recorded* rather than
*prevented*, the popup can afford to be genuinely helpful. The student is not being denied the
help — they are being told, and MIRA is remembering, that the demonstration was assisted until
they repeat it alone.

The prompt tells the mentor to say so: the student is aware of this, and when the brief marks a
skill "needs an unassisted demonstration", the mentor should encourage them to try it solo back
in the exercise so it locks in.

### Knowing when to hand off

If the student needs more than a couple of turns of clarification, wants to debrief their
performance, or wants a long discussion, the popup is instructed to say so explicitly and point
them at the standalone mentor — which has their full history and can create practice exercises,
neither of which the popup can do.

## 3. Tools

One: **`get_material_section`**, fetching a one-to-three paragraph excerpt of a course material
near a named anchor. The digested `<material_summaries>` blocks are already in the prompt; the
tool exists for when the exact wording matters.

No exercise creation, no learning-history retrieval, no session lookup. That is the whole
difference in capability, and it is what "narrower, in-context version" means concretely.

## 4. What gets recorded

Unlike standalone mentor chats — which are skipped unless the mentor flags them — **popup
sessions are always summarized**, with a **warm-up floor of one human turn**. A popup with no
parent exercise resolved is skipped, as is any manager-owned session (including a popup opened
during a manager's test-drive of a draft exercise, which carries no test flag of its own).

Every evidence item from a popup session is tagged `assistance_context: mentor_popup`
unconditionally — the popup mentor is by definition assisting, so unlike the standalone
mentor's per-item `guided` flag there is nothing to decide. `learning/state_service.py` treats
that tag as assisted: it **cannot drive a criterion to `mastered` on its own**, holding it at
`partial` with `pending_unassisted` set until an unassisted mastery event reinforces it.

The extractor's framing for this kind: the human is a student mid-exercise who paused to ask
for clarification; the persona is a constrained mentor bounded by the parent exercise's
context; **there are no PERSONA_ERRORs** — it is not roleplaying mistakes.

### The knock-on effect on the parent session

Popup evidence does not just cap itself. When the parent exercise session is summarized, its
extraction context carries a **`mentor_popup_evidence`** list — the objective-tagged
observations produced while the popup mentor was actively helping. Where that list is
non-empty, the extractor is told to be **more conservative about `mastered`** for the
objectives named in it:

> A clean explanation in the parent transcript shortly after popup help on that objective is
> *expected* — the student was just walked through it.

It prefers `partial`, with an interpretation noting the help received, unless the parent
transcript shows unmistakable independent demonstration: applying the concept in a new context,
correcting an unrelated mistake, and so on. **Objectives not named in the list are unaffected** —
one unrelated syntax question during a popup must not downgrade a whole session's evidence.

Finally, popup evidence rides along on the parent exercise but is **never an attempt at it**
(`exercise/state_aggregation.py::_is_popup`), so it cannot be mistaken for the student's latest
attempt when the assessed completion dot is computed.

## 5. Things to keep straight

- **Two mentors, one advisor in the student's eyes.** They share a name in the UI and nothing
  else structurally: different prompt file, different tools, different recording rules,
  different voice.
- **The popup sees the live buffer; the standalone does not.** A student who wants help with
  the code in front of them wants the popup. A student who wants to talk about what they did
  wants the standalone, which works from summaries and stored code.
- **The cap is not a punishment.** It exists so that "mastered" keeps meaning "did it alone".
  A student who uses the popup heavily and then demonstrates the same skill unassisted ends up
  in exactly the same place as one who never opened it.
