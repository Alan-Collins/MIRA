Each mastery criterion leads with a **verb** that fixes what kind of student evidence
counts for that criterion. The verb sets the **floor for `mastered`**: when the session
shows the topic but not the demonstration the verb demands, the criterion caps at
`partial` (or lower). These standards credit only the student's own words and actions —
never the AI persona's statements, code the student copied or trivially edited from the
persona, or hidden tests passing.

What caps credit is the persona **supplying the demonstration itself** — writing the actual
command/code, stating the definition, or giving the answer — and the student merely copying,
echoing, or agreeing. A persona **hint that only names a direction or a tool** ("what could you
use to see what's in that directory?", or even "try listing the directory") does **not** cap
credit: if the student then composes and writes the specific command (or articulates the idea)
themselves, that is their own demonstration and earns full credit. Judge by who authored the
demonstration the verb demands, not by whether the persona spoke first. When the persona merely
prompted the student toward an action the student then performed unaided, credit it.

- **states / defines** — `mastered` when the student articulates the fact or definition
  **in their own words**. Selecting a correct option or agreeing "yes" with no
  articulation caps at `partial`; echoing the AI persona's wording is not evidence.
- **writes / implements** — `mastered` when the student **authors** code that performs the
  stated task; the code must be the student's own work, not pasted from the AI persona.
  **The `evidence_excerpt` must contain the code or command the student composed.**
  Describing, paraphrasing, or merely naming a command is not writing one, and caps at
  `partial` however accurate the description is — "cat will show the whole thing" is a
  description; `cat notes.txt` is the demonstration. If you cannot quote something the
  student wrote, the verb's floor is not met.
  **This covers modifying, extending, and refactoring working code** to meet a new
  requirement — changing existing code to a new spec is the same evidence act, because the
  student authors the diff (do not fall back to the literal reading for an "extends…"
  criterion). Passing hidden tests supports correctness but does not by itself prove the
  student wrote or understood the code; trivial edits to persona-supplied code cap at
  `partial`.
- **predicts / traces** — `mastered` only when the student states the outcome **before** it
  is revealed by running the code or by the AI persona. A correct statement made *after*
  the output or the persona's answer appears is confirmation, not prediction — it caps at
  `partial`. Check the ordering.
- **identifies / locates** — recognition *within a provided artifact* (e.g. "identifies the
  base case in this recursive function"). `mastered` when the student singles out the
  correct element **unprompted and unaided**. Caps at `partial` when they pick correctly
  only after the AI persona narrowed the field, or name the region but not the specific
  element. Distinct from `states` (recall with no artifact in front of them) and from
  `explains` (which demands the mechanism, not just the pointer).
- **interprets** — reads output, data, or an error the student did **not** produce and
  states what it means (e.g. "interprets the traceback, naming the failing call";
  "interprets this BLAST hit table"). `mastered` when the student gives an own-words reading
  of the artifact **before** the AI persona glosses it. Caps at `partial` when they restate
  fragments of the output without its meaning, or interpret correctly only after the persona
  explained part of it.
- **distinguishes / chooses** — `mastered` requires **both** the correct choice **and** a
  justification grounded in the actual distinction. A bare correct choice, a guess, or
  elimination without the real reason caps at `partial`.
- **explains / justifies** — `mastered` requires the **mechanism or causal *why***, not a
  restatement of *what* happens. "It raises `TypeError` because tuples are immutable, so
  item assignment is disallowed" is mastery; "it raises `TypeError`" alone states the what
  and caps at `partial`.
- **debugs / corrects** — `mastered` requires the student to **both fix the error and name
  its cause**. A fix reached by trial-and-error with no diagnosis, or applying a fix the AI
  persona identified, caps at `partial`.

**Verb outside this vocabulary (the `literal` fallback):** judge the behavior the label
names literally, by its ordinary meaning — the label itself must carry the bar. `mastered`
when the student produces the named behavior; `partial` when the student engaged with it but
did not fully produce it.

"Literally" governs the **behavior**, never the label's example strings. Where a label quotes
concrete forms to illustrate a technique, those forms are **illustrative** unless the label
says otherwise: score against the label's stated intent, and credit the same technique carried
out with different names or values. A label reading *"writes `"$sample"_out.txt` or
`${sample}_out.txt` to disambiguate a variable name from adjacent underscore characters"* is met
in full by `${filename}_hits.txt` — the trailing clause states the intent, and the student did
exactly that. Requiring the literal string would grade the example rather than the criterion.
