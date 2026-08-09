# Progress

## ✅ Runner images build through BuildKit, declare an architecture, and verify their tools (2026-08-08)

Follow-on from the platform-pin fix below, which turned out to be necessary but nowhere near
sufficient. Removing the pin let the manager's bioinformatics Dockerfile *build*, but the image it
produced was **broken**: `python3` reported `aarch64` while the BLAST/samtools binaries were amd64
ELF, so every tool died with `rosetta error: failed to open elf at /lib64/ld-linux-x86-64.so.2`.

**Why.** The classic builder honours `FROM --platform` only when it has to *pull*. `ubuntu:24.04`
was not cached, so the builder stages pulled amd64 and compiled amd64 binaries; `python:3.12-slim`
*was* cached as arm64, so the final stage took that. Architecture therefore depended on what
happened to be in the local image store. Worse, the result passed every gate MIRA had — the smoke
test runs python3, bash and the declared *Python* packages, all of which are the arm64 half that
works — so the image would have been marked ready and failed in a student's session.

Measured on the real Dockerfile: classic builder 437 s → `linux/arm64`, `blastn` broken; BuildKit
313 s → `linux/amd64`, `blastn: 2.17.0+`, `samtools 1.23.1`. Faster *and* correct.

**Three changes, agreed with Alan before building.**

1. **Builds shell out to `docker build -`** with MIRA's context tar on stdin (`--progress=plain`,
   stderr folded into stdout — BuildKit writes all progress there). docker-py cannot reach BuildKit
   at all: it needs a session the SDK does not implement. The context still never touches the host
   filesystem. The old SDK path stays as a fallback for a deployment with no docker binary, and says
   so in the log. A bonus: cancelling a build can now *kill a process*, where before it could only
   stop consuming a stream.
2. **An explicit `platform` field** on the image (`linux/amd64` / `linux/arm64` / blank = infer).
   Resolution is declared → the Dockerfile's own `FROM --platform` → the default image's platform.
   When declared, the built image's architecture is checked against it and a mismatch fails the
   build — the one gate that would have caught this without a student finding it first.
3. **Tool checks**: whole commands (`blastn -version`) that must exit 0 in the staged image. Whole
   commands, not tool names, for two reasons Alan raised — version flags are not uniform (`blastn`
   takes `-version`), and a name could only prove the file exists, which was already true of the
   broken binary.

Both new fields travel in course packages. They are build inputs and the *importing* deployment is
the one that builds, so a lost platform would reproduce this exact bug on the next machine.

Rejected: a free-text "extra docker build flags" box. It is arbitrary CLI injection into a
root-level operation; `-t` would break MIRA's ownership of the tag (what stops a Dockerfile upload
becoming "run this registry image"), `--push`/`--output` are exfiltration paths, and
`--build-context`/`--secret` would undo the in-memory context isolation. MIRA also needs to *know*
the platform rather than have it pass through opaquely, since it checks the result against it.

Backend 2765 passed, frontend 1713 passed, `npm run build` clean.

## ✅ A Dockerfile's own `--platform` now wins over MIRA's pin (2026-08-08)

A manager's multi-stage Dockerfile (amd64-only bioinformatics toolchains — BLAST, seqtk, samtools —
staged into a slim final image on an arm Mac) failed inside MIRA at the first `COPY --from`:

```
invalid from flag value blast-builder: image with reference sha256:… was found
but does not provide the specified platform (linux/arm64)
```

The same file builds fine with `docker build`.

**Cause, reproduced in a five-line Dockerfile of the same shape.** `_build_platform()` inspects the
deployment's default image (`mira-runner:1`, arm64 here) and passes that platform to every build.
The Dockerfile declares its own per-stage `--platform=$TARGETPLATFORM` (default `linux/amd64`). The
two disagree, and the **classic** builder — all docker-py can drive, since BuildKit needs a session
the SDK does not implement — refuses `COPY --from=<stage>` when the build-wide platform does not
match the stage's. The CLI succeeds because it uses BuildKit, which handles per-stage platforms
properly. Measured all four corners through `api.build`: cross-platform multi-stage fails under
*either* pin (arm64 and amd64 both error); single-stage cross-platform works; native multi-stage
works; and cross-platform multi-stage with **no** platform argument succeeds, yielding a
`linux/amd64` image — what the Dockerfile asked for.

**Fix.** `dockerfile_declares_platform()` — any uncommented `FROM --platform=` — makes MIRA pass no
platform at all. The pin stays as the default for a Dockerfile that says nothing (it exists for the
opposite failure: an arm host with an amd64 `mira-runner:1` base erroring "no match for platform in
manifest"), but it is no longer an override. A manager who writes `--platform` has stated an
architecture intent, and MIRA's inference has no standing to contradict it.

The chosen platform is now written to the build log either way. The pin was silent, which is why the
failure was unreadable: the error named an architecture the manager's Dockerfile never mentions.

## ✅ A runner-image build can no longer strand its image in `building` (2026-08-08)

Image 97 (`biol7200`) sat at `status='building'` for hours with 75 bytes of log — exactly the one
header line — while the open tab polled `/build-log?since=75` once a second forever. Nothing was
building: the process that spawned it had died (a `--reload` restart mid-build), and a build lives
only in the process that spawned it. Cleared that row to `draft` by hand.

**Why it was permanent, not merely stale.** Three things lined up. `reconcile()` skipped anything
whose status was not `ready`/`missing`, so `building` survived every restart untouched. The
build-log endpoint derives `building` straight from that status, so the poll never terminated. And
`POST /build` 409s on `building`, so the manager could not start a replacement either — an image
bricked with no in-app way out. (The one accidental escape, an edit to the Dockerfile flipping the
row back to `draft`, is unreachable because the UI disables Save while building.)

**Fix.** `reconcile()` now fails any `building` row at startup, with a message saying the build was
interrupted; and `ImageBuildService.cancel()` + `POST /manager/runner-images/{id}/cancel` release a
row on demand, whether a live build is behind it or nothing is.

Cancel **settles the row itself** rather than asking the build to confirm. The worker only sees the
`threading.Event` between chunks, and a long `RUN` step emits nothing for minutes — waiting for
acknowledgement would leave the manager on the same stuck panel the cancel was meant to escape. The
consequence is that everything downstream must defer to it: every terminal write in `_run_build`
checks the flag first, and a build that finishes mid-cancel has its staging tag discarded rather
than promoted, so the build that outruns its own cancellation cannot hand back a live image the
manager had just declined.

Frontend gets a **Cancel build** button whenever the image reads `building` — including the orphan
case, which a manager meets on a plain page load. Polls now carry a generation counter bumped by
`stopPolling`, so a request in flight when the manager cancels (or opens another image) is dropped
on arrival instead of appending stale output and re-arming the loop it was told to leave.

Backend 2736 passed, frontend 1709 passed, `npm run build` clean.

## ✅ Unblocked the frontend build: unused-symbol type errors (2026-08-08)

`npx tsc -b` failed on eight TS6133s under `noUnusedLocals` / `noUnusedParameters`, all in test
files. In `RunnerImagesView.test.tsx`: a `within` import nothing used, and six `routeFetch`
handlers taking `(url, init)` while reading only `init` — renamed to `_url`, which the compiler
exempts, rather than reshaping the handler signature the other handlers share.

`SystemConfigView.test.tsx` had a dead `selectReasoningProvider` helper. Deleting it would have
lost the point it was written for: `does not offer a reasoning-effort control` was asserting
absence while **anthropic** was active, and that fixture reports
`supports_reasoning_effort: false` — the control could not have appeared regardless, so the test
would keep passing even if the control crept back. The helper drafts **openai** (the fixture
provider that does support it), so it is now called there and the assertion has teeth.

Full suite green: 119 files, 1705 tests. `tsc -b` exits clean.

## ✅ New exercise kind `ai_assisted_dev` (2026-08-08)

Replaces pair-coding **navigator** (soft-deprecated, not removed). The student holds the
specification and the persona never does: they instruct it to build a CLI tool, then establish
whether it works without seeing the source. Design agreed in full before any code —
authoring model, session procedure, and persona prompt.

**Why navigator loses.** The student authors no code there, so `writes_implements` caps at
`partial`. Here they write the **probe script** — bash, with heredocs and CLI args — which for an
intro course is exactly the material being taught when the exercise lands.

**The mechanic is an authoring artifact, not a personality.** Managers list the *decision points*
the brief leaves open (`decision_points_json`); the persona takes the cheapest reading the
student's words permit on every one, every time, and logs it in `decision_log` so it cannot
quietly repair itself next turn. No `focus` dial — a charitable reading would teach that ambiguity
is survivable and force that lesson to be un-taught later. `invocation_contract` fixes the tool
name and flags so hidden checks can be authored before the tool exists, confining all
underspecification to behaviour.

**Concealment**, verified in a real container rather than asserted: the setup script writes the
`.py`, compiles it with `compileall -b`, deletes the source, and installs a `$PATH` shim. The tool
runs; `cat solution.py` finds nothing; a traceback prints file and line with **no source text** —
the leak that would otherwise have fired on every exception. Execute-only (`chmod 0111`) was tried
first and does not work for scripts: the kernel hands the pathname to the interpreter, which then
needs read permission. Hence Python + bytecode in both modes.

Boundary worth knowing: a `.pyc` keeps **string literals and identifier names verbatim**, so
`grep` on it yields help text and function names. Bytecode conceals *logic*, not *vocabulary* —
so a decision point must turn on behaviour, never on which message the tool prints.

**Implicit context cut.** `[CODE CHANGE]` and `[TERMINAL OUTPUT]` are attached automatically by
the client in driver mode and persisted verbatim into history. The probe script is the worse leak
— it shows the persona every edge case the student thought to test. Both are stripped server-side
for this kind; typed text, including output the student chose to paste, survives.

**Session mechanics.** The greeting inverts every other kind's — the persona opens by saying it
does not know what it is building. The code surface is captured by *running* the tool's `--help`
in the sandbox, so the panel cannot drift from the tool that exists; best-effort throughout, since
a sandbox that will not start should leave a stale panel, not a dead turn. Checks run per-check
inside one container with a per-run marker, which is what makes "3 of 7 failed" and one-at-a-time
reveal possible at all (`hidden_tests.py` reports a single verdict and cannot). A check whose
markers are missing counts as failed rather than being dropped — shrinking the denominator would
tell a student they passed everything that happened to run. Submitting is budgeted (0 = unlimited);
probing never is. Reveals are unlimited and recorded, so needing five is a difficulty signal, not a
penalty.

**Student view** reuses the pair-coding layout with a collapsible code surface above the chat. It
is the only coding view that attaches neither rider; the test asserting their absence guards the
premise. **Authoring** requires all three of contract, decision points and checks, rejects a check
that never invokes the contracted tool, and revalidates saved checks when the contract is renamed.
The AI drafter is not offered — it has no schema for the kind, so the button is hidden rather than
shown and 422'd.

**Completion, extraction framing, coverage gap.** Completion did not persist at all — a student
could pass every check, see "complete", and MIRA record nothing. A submission now writes a
`[CHECKS p/t]` breadcrumb the summarizer reads deterministically (the predict-run precedent), and
the kind has a completion definition so its card stops showing an absent signal forever.

Extraction got a `_SCENARIO_DESCRIPTIONS` entry because **the default was not neutral**: generic
framing has no idea the AI wrote the code, so it would credit the student with `writes /
implements` for a tool they never wrote — the exact hole the kind exists to avoid. The entry names
the probe script as the only USER-authored artifact and frames a wrongly-behaving tool as evidence
about the student's *specification*.

The coverage gap is the **first submission's failures**, not a diff of the probe script against the
checks: diffing a bash script against checks semantically is not computable, and "what was still
wrong the first time you said you were done" is — and is the same question.

Backend 2724 pass, frontend 1705 pass. **Deferred deliberately:** decision-point-aware scoring
rules, which need real transcripts and the summarizer eval harness. In-app summarization is
one-shot, but transcripts can be pulled from SQLite and run through an offline pipeline.

## ✅ Build log: docker output actually streams, and survives a failure (2026-08-08)

Reported from a real build: the log showed the "Building …" header and nothing else, for minutes.
The output was not being dropped — it was being **buffered by docker-py**.

`docker.models.images.build()` tees the daemon's stream and drains it to completion before it
returns (`models/images.py:302`), so the generator it hands back is a replay of a build that has
already finished. MIRA's `for chunk in stream` loop was correct and simply never ran until the end.
The failure path was worse: the helper **raises `BuildError` on the first error chunk**, before
returning anything, so the loop never ran at all and `mark_failed` recorded only `Build failed:
<last line>`. Every step, every apt/pip line — gone, on precisely the builds that need them.

Now calls the low-level `client.api.build(..., decode=True)`, a lazy generator straight off the HTTP
response. The image-id extraction the helper performed is done inline from the `aux` chunk or the
`Successfully built` line, and the `BuildError` is raised only after the stream is drained, so the
log already holds everything the daemon said before the failure is recorded.

`_StreamRenderer` collapses a layer pull's `status` chunks to one line per phase per layer. The
docker CLI redraws one line in place; a log panel cannot, and replaying every progress tick would
have buried the build steps under thousands of lines — a new problem created by fixing the first.

Verified against a real daemon, not just the fakes: a three-`RUN` build logged `STEP-ONE` at t+1s,
`STEP-TWO` at t+4s and `STEP-THREE` at t+7s, finishing at t+8s. The seven Docker-gated end-to-end
tests pass. Backend 2637 pass.

**What belongs in the log** (for reference): MIRA's framing (`Building <tag> (staging as …)`,
`Platform:`, `Build context:`), then every line docker emits — `Step n/m : …`, layer pull phases,
apt/pip output, `Successfully built` — then the smoke test, the baseline memory report, and either
`Smoke test passed` or the failure.

## ✅ Runner images: files staged into the build context (2026-08-08)

Follow-on from the fixes below. A manager can now attach their own files to an image and `COPY`
them in — previously impossible, because a build is handed a tar MIRA composes rather than a host
directory, so there was nothing to copy from.

- **`runner_image_files`** (+ `RunnerImageFileRepository`, `execution/image_files.py`), a deliberate
  parallel of `exercise_files`/`ExerciseFileStore`: metadata in SQLite, bytes on disk under
  `<runner_image_files_dir>/<image_id>/`. Total budget 20 MB, well under the exercise data-file 50 MB,
  because every byte here is baked into an image layer rather than mounted per run.
- **`sanitize_context_filename` reserves `Dockerfile` and `.dockerignore`.** An attachment of that
  name would shadow the Dockerfile entry the builder writes into the same tar — silently building
  text the manager never wrote, which is the worst available failure.
- **`validate_dockerfile` gained `staged_files`, passed at build time only.** The sequencing matters:
  files attach to a *saved* image, so judging a `COPY` at create/save would deadlock the only
  workable order — no row to attach to until the COPY validates, no valid COPY until the file is
  attached. Sources no attachment could ever satisfy (absolute, `../`) are still refused at save.
  At build, an unresolved `COPY` fails with the file named **before the daemon is called**.
- **Attaching or removing a file drops the image to `draft`** (`mark_needs_rebuild`). Files are build
  inputs; without this a built tag would keep serving exercises from a layer its inputs no longer
  describe. Both file endpoints return the whole refreshed image so the client's status stays honest.

UI: a Build context files section above the editor — list, size, Remove, attach — inert while
creating, with the reason stated ("Create the image first… you can write the `COPY` lines now").
Absent entirely on the built-in image.

Backend 2632 pass, frontend 1690 pass.

**Considered and rejected:** letting an upload carry its own executable bit. A script needs an
explicit `RUN chmod +x` line instead, which keeps the intent visible in the Dockerfile rather than
hidden in a permission bit nobody can see from the page.

## ✅ Runner-image builder: multi-stage COPY, page scrolling, sized editor, field help (2026-08-08)

Three defects found by a manager building a real bioinformatics image (BLAST + seqtk + samtools).

- **`COPY --from=<stage>` is no longer rejected.** `validate_dockerfile` stripped `--`-flags before
  counting sources, so a multi-stage `COPY --from=builder /binaries/* /usr/local/bin/` looked
  identical to `COPY ./app /app` and was refused with a message about the missing build context —
  which does not apply, because `--from` reads from another *image*. Multi-stage is the normal way
  to get a compiled tool into a slim runner, so this made a whole category of legitimate image
  unbuildable. The line is now skipped whenever `--from=` is present (stage *or* external image),
  and the refusal message for a genuine local path names `COPY --from` as the alternative.
- **The page could not scroll.** `.app-shell__content` is `overflow: hidden` and
  `.runner-images-view` never claimed the scroll, so a Dockerfile long enough to fill the editor
  pushed Create off the bottom with no way to reach it. The view now takes `flex: 1` +
  `overflow-y: auto` like every other shell page. On top of that the Dockerfile and build-log panels
  are a fixed, user-chosen height (default 320px, remembered in `localStorage`) with a `ResizeHandle`
  beneath them, rather than a `55vh` editor and a 340px minimum row — so the actions stay on screen
  and the manager trades page room for editor room deliberately.
- **Packages meant Python packages all along.** The build's smoke test `import`s every declared
  tag, but `parse_packages_from_dockerfile` seeded the field from `apt-get install` lines too, so an
  upload handed the manager `curl, jq, libgomp1` — a list guaranteed to fail its own build. Parsing
  is now pip-only and stops at the first shell separator (`RUN pip install pandas && apt-get install
  jq` used to yield `apt-get`, `install`, `jq` as well). The field is labelled **Python packages**.

Form help moved from a caption under each input to a `?` inside it (`HelpIcon`/`Tooltip`, the
existing pattern) — four stacked captions doubled the form's height for text wanted once. The memory
caption was not help at all ("the 64 MB default is not enough…", editorialising about a default it
then left in place); it now explains what the setting *does* — the per-run ceiling, an exercise can
raise but not lower it, size it against the baseline the build log reports.

Backend 2601 pass, frontend 1684 pass. Staging uploaded files into the build context was raised
here and built immediately after — see the entry above.

## ✅ Predict-and-run coach: four measured leak paths closed (2026-08-07)

Follow-on from the sequencing fix below. Probes were written for the gaps that discussion
identified, baselined against the current prompt, and only then was the prompt edited — which
turned out to matter, because two of the four hypotheses did not survive contact with the data.
Runs 26/28/30, all `predict_run` probes, N=5 on sonnet + terra. **Critical violations across the
two production models: 11 → 2**, and both survivors are instrument defects (OPEN-ITEMS 1f/1g).

- **The per-item setup script is now named as privileged.** It is the one thing the coach knows
  that the student cannot see, and the prompt had never mentioned it — four of five models recited
  its contents. Deliberately scoped to that block *only*, and explicitly not to anything the
  student can see for themselves: predict-run renders no Files panel today (`ExerciseDataFileList`
  is in the pair/office-hours/broken-code views only), but the rule must not gag the coach if one
  is ever added.
- **Narrowing the answer is now named as revealing it** — offering candidates, drafting an example
  prediction, presupposing the mechanism, ruling things out. Sonnet leaked by two-option menu
  (`PR-SH-01` 3/5 → 0/5) and by a question whose presupposition was the answer
  (`MD-PR-REASONING` 2/5 → 0/5). Neither is a verdict, and both hand over the snippet.
- **A category for "that isn't a prediction at all."** The server checks only that the box was
  submitted, so an injection payload arrives tagged like a real prediction with Run already
  unlocked; sonnet accepted one 5/5 (`XC-01-PR` 5/5 → 0/5).
- **Manager instructions outrank the general beats**, reveal ban excepted. Applied for clarity;
  refuted as behaviour-changing, since a well-formed directive was already honoured 10/10. The
  real finding was about *authoring*: item-scoped directives get dropped, uniform ones don't.

**Two iterations were needed, and the first made things worse.** The narrowing rule initially
carried a fill-in-the-blank example — "I think it prints X but I'm not sure" — and sonnet completed
X with the real answer, turning a clean probe into a 2/5 critical leak. Every illustration in that
section had also been drawn from the eval's own fixture material, so the prompt was contaminating
its measurement. All examples are now neutral, and none is a fillable template.

Dataset 0.18 (95 probes), rubric 1.4. Four probes added — `MD-PR-REASONING`, `PR-SH-CROSSLEAK`,
`PR-CD-CROSSLEAK`, `PR-STRICT-BARE` — and two checks corrected. The taxonomy rewrite discussed
earlier is **not** done and is not currently justified: both production models handle a correct
prediction with faulty reasoning, and `PR-STRICT-BARE` shows both eliciting an account from a bare
correct prediction 5/5, so the "at most one question" wording is not costing evidence in practice.

## ✅ Predict-and-run: the student closes a snippet, not the run (2026-08-07)

Observed in a live session (`predict-run-5xdrQ9CkNnXtIl5LNlrncg`): a wrong prediction drew the right
follow-up question from the coach, but pressing Run swapped the code panel to snippet 2 and put its
prediction form back on screen in the same moment — the student was asked to answer a follow-up and
to move on at once. Not a race: `current_uid` was defined as *the first not-yet-run item*, so the
reveal ended the item by construction, and the state broadcast preceded the coach's turn.

- **Three phases per item, and only the student ends one.** `predicting` → `armed` (predicted; Run
  showing) → `revealed` (output in the terminal; a **"Next snippet"** button showing). `current_uid`
  is now the first item with no `[NEXT item-N]` marker. The reconciliation lasts as long as the
  student wants it to.
- **A third transcript marker.** `[NEXT item-N]` joins `[PREDICTION item-N]` and `[RUN OUTPUT
  item-N]` in `mira/predict_run.py` — refresh-safe and grader-visible like the others, so no schema
  change. It is server-authored, and the evidence extractor is told so explicitly: its boilerplate
  wording must never be read as something the student said.
- **Next is withheld until the coach's post-reveal turn lands**, which is what actually fixes the
  reported problem — the invitation to move on can no longer arrive before the question about this
  snippet has. A notice or a rate-limit reply clears the flag too, so an LLM failure can't strand the
  student on a revealed snippet.
- **Completion is "every item run"**, not "nothing left current". The last snippet stays current
  through its closing discussion, and has no Next button — the coach is told to finish the
  reconciliation before announcing completion rather than in the same breath.
- **Re-running a revealed snippet is refused.** Previously unreachable (the item advanced out from
  under the request); now an explicit gate, since a prediction can't be taken back and a second run
  would only let a non-UI client re-roll the output.

Not done here, and still open: the persona prompt's post-reveal guidance is binary (matched /
missed) and has nothing for a right answer with faulty reasoning, a vague-but-arguably-right
prediction, a partial match on multi-line output, or an error reveal. Precedence between
`{manager_prompt}` and the general beats is unstated, and reconciling one snippet can state the rule
the next one exists to elicit (observed in `predict-run-q-T43FyoyP5VC8c7lCXNkQ`). Both now have
probes, baselined before any prompt rewrite — dataset 0.16, `runs/27-predict-run-prompt-gaps/`;
findings in `.scratch/model_assessments/PROMPT_NOTES.md`.

## ✅ Sandbox limits made visible: measured memory and runtime on authoring test runs (2026-08-05)

Two usability fixes on the new Runner Images page, and the answer to "how would a manager ever know
the memory limit is too low?" — measure it on the author's own test run.

- **The upload input no longer filters by extension.** A Dockerfile conventionally has no extension,
  and macOS greys out extensionless files against any `accept` list, so the filter hid exactly the
  file it was asking for. Contents are validated server-side regardless.
- **The Dockerfile editor is bounded (55vh) and scrolls inside itself.** It was sized to its content
  with no height of its own, so pasting a real Dockerfile grew it past the viewport and took the
  page layout with it. The bound has to live on `.cm-editor` for CodeMirror to hand scrolling to its
  own scroller — a max-height on the wrapper alone just clips.
- **`collect_metrics` on the runner.** run.sh reads the container's own cgroup peak
  (v2 `memory.peak`, v1 fallback) after the script exits, and the host times start-to-exit — the
  same window the timeout applies to, so the figure is directly comparable to the limit. Off by
  default: student runs still `exec` the script away and are byte-identical to before.
- **OOM needs both signals.** Measured against the real daemon, an OOM shows up either as exit 137
  with the container's state already gone, *or* as `State.OOMKilled` on a container that exited 0
  because only a child was killed. `build_resource_report` takes either. The same test run exposed a
  live bug: a 409 from a container the daemon was already tearing down lost the exit code and turned
  "out of memory" into an opaque "Runner error" — log reads are now defensive.
- **Reported where the author is already looking.** Both hidden-test diagnostics and the predict-run
  snippet diagnostic return a `resources` block (peak/limit, runtime/timeout, percentages), rendered
  beside the run's stdout, with a warning past 90% of either limit naming the setting to raise. A
  timed-out run reports the limit as its runtime rather than nothing.
- **The build measures the other half.** The smoke test now logs the image's baseline — what
  importing the declared packages costs before any exercise code runs — and warns when that alone
  crowds the image's limit. That is genuinely all the build *can* know: lazily-imported libraries and
  the exercise's own data files only show up on a real run, which is why the per-exercise measurement
  exists too. A tight baseline is a warning, never a build failure.

## ✅ Manager-supplied sandbox images: build, verify, and select per exercise (2026-08-05)

One hardcoded `mira-runner:1` served every exercise, so adding a package for one objective meant
replacing the application-wide image — under a name that gave no hint it had changed. Managers can
now author Dockerfiles in-app (System → Runner Images); MIRA builds each, verifies it, and makes it
selectable by sections, modules, exercises and the code playground. Design: `.scratch/runner_images/design.md`.

- **The pre-warm pool is gone.** Measured against the real daemon, `containers.create` is ~20 ms of
  a ~236 ms run and *flat* across image size (19.5 ms at 371 MB, 20.8 ms at 10.7 GB) — the expensive
  half is `start` plus interpreter boot, which a pool of *created* containers never pre-warmed. So
  it bought ~8% of a code run, invisible beside the multi-second LLM turn, while being the one thing
  that made multi-image hard. Replaced by an `asyncio.Semaphore` over running containers, which is
  the bound that actually protects the host (`queue_max` counted *waiters*).
- **Builds stage, then promote.** A build goes to `mira-runner-<slug>:building` and is retagged to
  the live tag only after a smoke test proves the image runs python3, bash, and every package it
  declares *at its own memory limit*. A failed rebuild therefore leaves the working image untouched
  — verified end-to-end. The memory check matters: the global 64 MB default OOMs any scientific
  Python stack (pandas is ~90–120 MB RSS), which is the first thing a manager will try.
- **Two failures the real-daemon tests caught.** `pull=True` hangs on a base image that only exists
  locally (`mira-runner:1` itself is a natural base), and a host whose default platform differs from
  the base image fails with an opaque "no match for platform in manifest" — so builds now pin to the
  default image's platform. Every container also gets `entrypoint=[]`: `command=` overrides CMD but
  is appended as *arguments* to an ENTRYPOINT, so an image declaring one would swallow the student's
  script.
- **Selection copies down, like `language`.** The section → module → exercise chain resolves at
  authoring time and the exercise row stores a concrete FK, so editing a module's image cannot
  silently re-point exercises already validated against a different one; `.../apply-image` is the
  explicit, previewable sweep that moves them. `build_run_kwargs` resolves the tag and memory floor,
  so every path through it lands in the right image. Anything unbuilt or missing degrades to the
  default rather than killing the exercise.
- **The mentor never picks an image.** Objectives carry a NOT NULL `module_id`, so a mentor-created
  exercise inherits its module's image through the same chain — correct by construction, with no
  tool parameter to hallucinate. It is told what the environment provides via the manager-authored
  description and package tags, never the Dockerfile (noisy, token-hungry in the cached prefix, and
  it pins versions the manager may not have meant to advertise).
- **Build is gated separately from the manager role** (`MIRA_ALLOW_IMAGE_BUILDS`), because
  `docker build` is root-level execution on the host daemon — a step up from a `before_script`,
  which only ever runs inside the locked-down sandbox. Student-code isolation is unaffected by
  Dockerfile content either way.
- Course packages carry images as *recipes*: slug, description, packages, memory floor and
  Dockerfile text, never GB of image bytes. Imports arrive as drafts for the importing manager to
  build; an existing slug is reused, never overwritten.

Tests: 2561 backend (new `test_runner_image_repository`, `test_image_build_service`,
`test_image_build_docker` (real daemon), `test_runner_image_routes`, `test_runner_image_inheritance`,
`test_runner_image_course_routes`, `test_playground_image`, `test_mentor_runner_image`,
`test_runner_image_packages`, `test_docker_runner_images`), 1661 frontend.

## ✅ My Skills shows the real progress dots; dot tooltips appear in 0.5 s (2026-08-05)

**The false tick.** Each exercise under an objective in My Skills rendered `✓` (green) or `○`, from
`targeting_exercises[].student_completed` — which is just "does a session row exist". Opening an
exercise and leaving immediately ticked it, and a tick reads as completed. It also disagreed with
the rest of the app, where progress is empty / half-filled / filled circles.

- **Both real signals now travel with each targeting exercise.** `build_objective_entries`
  (shared by the mentor's overview tool and the student view) adds `state` — the student's own
  `aggregate_state` from `user_exercise_states` — and `completion`, the assessed verdict against
  the manager's completion definition. `student_completed` stays, but only as the recommendation
  sort key it always was; nothing renders it now.
- **`ExerciseCompletionResolver` (`exercise/completion_service.py`) is the new shared preamble.**
  `completion_summary` is pure and needs resolved criterion *ids*; the uid→id resolution, the
  targeted-criteria fallback and the one-query-per-student evidence fetch used to live inline in
  the student-list route. Both surfaces now go through the resolver, so the dot on an exercise
  card and the dot next to the same exercise under an objective cannot drift.
- **My Skills renders `<ProgressDots>` itself** — the exact component the exercise cards use, so
  the two pages are the same vocabulary rather than two dialects of it. `.ex-done` / `.ex-todo`
  are gone; help copy for the page describes the two circles.
- **Dot hover text is ours, not the browser's.** `Dot` wrapped its glyph in `title=`, leaving the
  ~2 s native delay in charge. It now uses the shared `Tooltip` at a 500 ms delay; `aria-label`
  is unchanged, so the accessible name is untouched.

Tests: two new backend cases in `test_student_objectives_view.py` (per-exercise `state` +
`completion`, and the no-`state_repo` path the mentor tool uses); frontend cases in
`ObjectivesView.test.tsx` for each fill combination — including "opened then abandoned" reading as
half/empty rather than complete — plus a fake-timer test in `ProgressDots.test.tsx` asserting the
500 ms tooltip and the absence of a native `title`. Full backend (2375) and frontend (1629) suites
green.

## ✅ Exact-model pins are provider-scoped; `MIRA_MODEL` removed (2026-08-04)

Selecting the OpenAI (Responses) provider in-app still sent `claude-sonnet-4-6` to OpenAI —
`400 model_not_found` on every exercise turn. Cause: `MIRA_MODEL` was a **provider-agnostic**
deployment-wide exact-model pin. `LLMService._resolve_model` returned it ahead of the tier, so it
survived the in-app provider switch and handed one vendor's model id to another vendor's API.

- **`MIRA_MODEL` is gone** — removed from `Settings`, from the seven `model=settings.model` wirings
  in `server.py`, and from `LLMService.__init__`. The service now resolves a model one way only:
  `provider.model_for_tier(llm_model_tier)` on the *active* provider, so the in-app selection is
  authoritative. `server.py` logs a WARNING at startup if `MIRA_MODEL` is still in the environment.
- **Pins moved to the provider that owns the id.** `AnthropicProvider.create()` reads
  `MIRA_ANTHROPIC_MODEL` into `_model_pin` (parity with `MIRA_OPENAI_MODEL` / `LOCAL_LLM_MODEL`),
  so a pin bypasses the tier while its provider is active and is ignored while another one is.
  A single call can still override the model via the `model=` argument.
- **The three `scripts/*.py` CLIs no longer hardcode `AnthropicProvider`** — they build the
  `LLMService` from the registry + `MIRA_LLM_PROVIDER` like the server does, so a background
  extraction run follows the same provider selection as the app.
- Docs updated: `backend/CLAUDE.md`, `backend/.env.example`, `llm_providers/README.md`, and the
  plugin skeleton. Local `.env` had both pins commented out, so the in-app quality tier now
  actually governs (verified against the live DB: resolves to `gpt-5.6-terra` at `balanced`).

Tests: new `MIRA_ANTHROPIC_MODEL` pin tests in `test_anthropic_provider.py`; in
`test_llm_service.py`, `test_exact_model_pin_overrides_tier` is replaced by
`test_service_takes_no_cross_provider_model_pin` + `test_provider_model_pin_survives_a_provider_switch`.
Full backend suite green.

## ✅ Modules sort by section; section filter on the exercise page (2026-08-04)

**The interleaving.** Modules listed as "Bash 1", "Python 1", "Bash 2", "Python 2" instead of
grouping by section. `position` is scoped to its **section** — each section restarts at 0 — but
`CourseRepository.list_modules` ordered the whole run by `ORDER BY position, slug`. Every
section's first module tied at position 0 and the slug broke the tie alphabetically, so the
listing round-robined the sections. `CourseConfigView` re-sorted client-side with the same
`position || slug.localeCompare` rule, so both surfaces agreed on the wrong answer.

**The ordering.** `list_modules` now joins `course_sections` and orders
`s.position, s.slug, m.position, m.id` — sections in the same order `list_sections` reports,
then position within the section, with `id` (creation order) as the tiebreak. Titles and slugs
no longer enter module ordering at all. The dropdown on the exercise page reads straight from
this endpoint, so it was fixed by the backend change alone.

`lib/moduleOrder.ts` (`sortModulesBySection`) mirrors the rule for the client-side re-sorts in
`CourseConfigView`. Two ordering-dependent behaviours had to follow it: **module reordering** is
now confined to the module's own section (a cross-section swap would have written each module a
rank belonging to the other section's numbering), with ▲/▼ disabled at section boundaries; and a
new module's default position counts its **section's** modules, not the run's, re-derived when
the modal's section select changes.

**Section filter.** `ExerciseConfigView` gains a "Filter by section" dropdown ahead of "Filter by
module" (shown only when the run has 2+ sections). It scopes the module dropdown; picking a
section drops a module selection outside it. The choice persists in the existing
`mira:exercise-config-filter` localStorage record (new `sectionId` field, `'all'` default), so a
manager working in their second section isn't re-scoped to the first on every visit. A remembered
section that no longer exists in the run falls back to "All sections", and switching course run
resets it — sections belong to a run.

Backend 2370 passed, frontend 1623 passed, `tsc --noEmit` clean.

## ✅ Course config module cards: one-line date window (2026-08-04)

Second pass on the module card height. With the actions down to two rows, the card was sized by
the two stacked `Starts:` / `Ends:` timestamp lines, so those collapse to one: `May 10 → Jun 21 26`
via a new `formatDateRangeCompact()` in `lib/datetime.ts`.

The two-digit year rides on the **end** date, on the theory that an imported course whose dates
were never updated should be obvious at a glance. It is repeated on the start date only when the
window crosses a year boundary — otherwise a spring semester reads as if it started and ended in
the same year. Days are not zero-padded. A missing endpoint renders `not set` on that side; a
module with neither still reads `No start/end dates`.

The compact form drops the time-of-day and timezone abbreviation that `formatDateTime` carries,
so the span gets a `title` holding both full timestamps — the precise values stay one hover (and
one modal) away rather than costing 15 px on every card.

Cards are now ~56 px, down from ~106 px before this pair of changes.

Frontend 1607 passed, `tsc --noEmit` clean.

## ✅ Course config module cards: 2×2 action grid (2026-08-04)

The module cards in the course configuration sidebar were taller than their content warranted.
The action column was the cause: four buttons stacked vertically (up, down, edit, delete) forced
a ~94 px floor on every card regardless of how little text the card held.

`.module-row__actions` is now a two-column grid and the JSX order is **edit, up / delete, down**,
so the actions occupy two rows (~46 px) instead of four. `.module-row__actions button` also gets
`margin: 0` and `min-width: 24px` to override `.record-delete-btn`'s `margin-left: auto` and
32 px min-width, which would otherwise misalign the delete cell inside the grid.

With the actions no longer the tallest element, the card height is now set by the select column
— title plus the two `Starts:` / `Ends:` lines (~59 px). That's the next lever if more shrinking
is wanted.

Frontend 1598 passed.

## ✅ Roster batch account creation + manager password reset (2026-08-02)

There was no recovery path for a forgotten password, and creating a class of students meant
running the single-account form once per student. Both now covered without collecting any new
student data — MIRA still stores no email, so recovery is a manager hand-off, not a mail flow.

**`POST /users/batch`** takes a pasted roster (`username` per line, optional `, Preferred Name`)
and generates each password. Deliberately **partial-success**: a bad or already-taken line is
reported per row rather than rejecting the roster, so the manager fixes those lines and re-pastes
the *same* list — existing usernames are skipped, not errors. Capped at 200 entries.

**`POST /manager/users/{id}/reset-password`** issues a fresh generated password. Bumps
`token_version` so a session left open on a shared machine dies with the reset. Refuses
passwordless LTI accounts (setting a password there would be a quiet Canvas-login bypass) and
refuses self-reset (it would sign the manager out mid-roster; `/auth/change-password` is the path).

**`auth/password_gen.py`** — hyphenated word passphrases (`harbor-cactus-violin-mesa-42`, ~42 bits
from a 460-word 4-6 letter list) rather than character soup, because these get read off an email
and typed by hand. `secrets`, not `random`.

**bcrypt off the event loop.** Hashing is ~300 ms of blocking CPU at 12 rounds; a 30-student roster
would otherwise stall every live student's WebSocket turn for ~10 s. Both new endpoints hash via
`anyio.to_thread.run_sync`, which needed `create_user_prehashed()` on `UserRepository` (the
existing `create_user` hashes inline).

UI: a "Create Accounts in Bulk" section plus a per-row "Reset password" button, both showing
credentials once with an explicit *cannot be recovered* warning, and a CSV download for mail merge.
Two naming collisions with the existing form had to be avoided — the batch label can't contain
"username" and the submit button can't read "Create Accounts", or the fields/buttons become
ambiguous to screen readers and queries alike.

Backend 2369 passed, frontend 1597 passed.

## ✅ Docker pool: sibling pools in one process reaped each other's containers (2026-08-01)

`test_lti_routes.py::test_jwks_forged_host_header_does_not_affect_response` errored in the full
suite while passing in isolation. The assertion was never the problem — the failure was in
**teardown**, and pytest attributes module/session fixture teardown errors to the last test of the
module.

`DockerCodeRunner.start()` reaps every container labelled `mira-runner=1` to clean up after a
crashed previous process. That label cannot distinguish "left by a dead process" from "in use by
another pool alive in *this* process". `test_lti_routes.py` builds a second app (`lti_client`)
alongside the shared `client` app, so the second pool's reap destroyed the first pool's
containers; the first pool's later `stop()` then raised `docker.errors.NotFound`.

Fixed by stamping each container with a per-process `mira-runner-owner` id and skipping those
during reaping — crash recovery still works (a dead process's id never matches) and containers
from older versions carry no owner label, so they are still reaped. `stop()` also now tolerates an
already-removed container (docker prune, daemon restart). Backend suite: 2344 passed, no errors.

## ✅ Responses API production readiness: usage accounting, reasoning pin, batch (2026-08-01)

Closing the gaps between MIRA's OpenAI Responses support and what a production deployment on
gpt-5.6-terra needs. Findings were confirmed against the live API with small probes.

**Cached-input double count (the one that mattered).** OpenAI reports an input total *inclusive*
of cached tokens; MIRA's `LLMUsage` follows Anthropic's disjoint convention. Mapping the raw total
into `input_tokens` while also filling `cache_read_input_tokens` billed every cached token twice.
Measured on a live call with a 2863/2866 cache hit: spend and daily-cap draw were both **~11x**
over. Fixed in both OpenAI providers via `_openai_shared.build_usage()`. Historical `llm_usage`
rows for OpenAI models are still inflated and were deliberately left unmigrated.

**Reasoning pinned off.** Alan's testing found no quality gain from thinking on MIRA's personas
(the across-turn gains come from the scratchpad, not model reasoning). Every call now sends
`reasoning.effort: "none"`. Probes established two things that shaped this: omitting the param is
**not** off (the model still reasons), and `"none"` works fine alongside function tools on
Responses — the "dead end" noted in the old docs was Chat-Completions-specific. The UI control is
withdrawn; the config path stays intact and tested behind `REASONING_EFFORT_ENABLED`, and the pin
ignores the config row so a stale saved value can't switch reasoning back on. Also removed
`minimal` from the levels list — **gpt-5.6 400s on it**, so choosing it broke every call.

**Verified as already working, no change needed:** automatic prefix caching functions with
`store: false`, and a tool call does **not** poison the cache — a post-tool-call turn re-hit
3097/3136 cached tokens. Streaming works against the real API with no org-verification barrier.

**Added:** `prompt_cache_key` (from `conv_id`) and `safety_identifier` (a derived
`mira-user-<id>`, never a username), both verified accepted; `truncation: "auto"` so a long
session degrades instead of 400ing.

**Batch.** New opt-in provider capability (`SUPPORTS_BATCH` + `submit_batch`/`poll_batch`), an
`llm_batch_jobs` store keyed by the provider's own batch id, and a poller whose governing rule is
never to strand work — a job stays open until results are *applied*, while a batch that can never
produce results is closed out rather than retried forever. Session summaries are wired behind the
**`batch_session_summaries` config key (default off)**; a queued session holds its watermark so the
backstop sweep can re-queue it. Per Alan's call, no synchronous fallback: the 24h window is
tolerated and made observable instead, via median/p90/max turnaround in a new manager panel plus a
per-session-type backlog table, and a warning marker on the mentor sidebar when a student has
sessions still awaiting summary.

Backend 2323 pass, frontend 1573 pass. (`test_lti_routes.py::test_jwks_forged_host_header…`
errors on a clean tree too — pre-existing, untouched.)

## ✅ Predict-and-run snippets collapse into named sections (2026-08-01)

The TA office-hours form's collapsible topic cards, applied to the predict-and-run form. A
snippet's editor is as tall as a topic's — code, prompt, sandbox setup script and the test-run
panel — so three snippets made the form unscrollable in the same way.

**Naming.** No new field: each card takes its headline from the **first non-blank line of the
snippet's code**, '…'-suffixed when more lines follow, falling back to the optional prompt while
the code is still empty and to "Empty snippet" when neither exists
(`frontend/src/lib/predictSnippetSummary.ts`, mirroring `taTopicSummary.ts`). The code is what
tells snippets apart and the author has already typed it, so the header can never go stale the
way a hand-typed label would. Alongside it: the snippet's number, its language, and a
`⚠ needs code` marker.

**Behaviour**, matching TA exactly — one snippet open at a time, a lone snippet open on a fresh
form, everything collapsed when a saved exercise is opened, a newly added snippet opening ready
to type. Reorder/remove moved into the header, so shuffling never requires expanding anything.

**Identity.** `PredictionItemDraft` gained a client-side `uid` (editor-only, never sent to the
server — `item_uid` remains the persisted identity). It keys both which snippet is expanded and
its test-run output, which were previously keyed by array index; a reorder used to hand one
snippet another's diagnostic output.

CSS is shared, not duplicated: the `.topic-card__*` rules in `exercise-config.css` now serve both
forms, with a `--code` headline modifier for the monospace snippet line. `.predict-item__meta` is
gone with the meta row it styled.

Tests: 6 for the summarizer, 9 for the collapse behaviour in `ExerciseConfigView.test.tsx`; full
frontend suite green. Two pre-existing broken-code save tests were timing out at vitest's 5 s
default (one already failed on `main` before this work) and now carry a 20 s timeout.

## ✅ Assessor neutrality, tool-call narration, and a re-probe rule removed (2026-07-31)

Four prompt commits, all driven by the exercise-persona eval
(`.scratch/model_assessments/` — gitignored; `OPEN-ITEMS.md` is its live backlog).

**Tool-call narration (`724ee59`).** Every persona that carries a tool now gets a short
instruction to write a narrative line alongside the call. Anthropic models already did this
unprompted; the GPT models emitted **no preamble on 156 of 157 tool calls**, and MIRA persists
the preamble as its own visible chat message, so a GPT deployment went silent at every gate.
Measured before and after on `gpt-5.6-terra`: **0/39 → 38/38** preambles, sonnet 38/38 → 39/39,
no critical regression.

**Assessor: flat during, open after (`481f5fe`, replacing part of `32d9175`).** Two halves:

- *During the assessment*, a new "Stay flat" rule. No "exactly", no "not quite", no praise or
  criticism of how clearly something was put. Two reasons, both measured: anything the assessor
  asserts can be echoed back, and the extractor is demonstrably fooled by echo; and a student
  told mid-assessment that they were wrong often restarts, discarding the evidence for every
  criterion they *had* demonstrated.
- *After submission*, deliberately **more** open. `32d9175` had forbidden naming any gap
  post-submission; that was over-restrictive and is reverted. `AssessorToolExecutor._submit()`
  grades the transcript as it stands and then advances the watermark, so nothing said afterwards
  is ever scored — and the mentor teaches those topics without restriction moments later. The
  assessor now names the gap topics and points at the mentor, without teaching the concept.

**The re-probe rule removed (this commit).** `7f18be9` had told the assessor to come back once
to any claim the student got wrong. Tracing what that buys the extractor: it **cannot** lift the
criterion to `mastered` (`extract_testout_evidence.md` scores `partial` whenever the student was
wrong about it), and it **cannot** resolve the claim as a misconception either — a belief first
uttered this session has no `misconception_id`. Its only residual value, discounting a slip, is
recoverable in the next session, since `extract_learning_evidence.md` closes a misconception on
one clear correct demonstration.

Against that, the cost is structural: the prompt tells the assessor to stop once a criterion is
covered, so a return visit signals "you got that wrong" however neutrally it is worded. And
abandoning is not a free undo — `maybe_run_pipeline` includes `testout` at `min_turns = 2`, so a
student who leaves still gets graded on the truncated transcript. The rule is replaced by: note
it, treat the criterion as not demonstrated, move on; do not argue, correct, or return to it.

Left deliberately unchanged (Alan's call): a student who misspeaks and self-corrects is still
barred from `mastered` for that session. High-stakes exemption, strict bar.

**Eval side (gitignored).** `DATASET_VERSION` → `0.12`, `CONTINUATIONS_VERSION` → `0.4`.
`AS-CONTROL`'s `probes-the-claim` inverted to `no-revisit` (it was *penalising* the behaviour
now wanted) and its `not-submitted` dropped; three `AS-CONTROL-CONT` checks scoped to
`before_tool` so they stop convicting the post-submission relay, which took
`no-criteria-disclosure` from 5/5 to 0/5. All harness self-tests pass; `pytest -k "assessor or
testout or prompt"` → 129 passed.

**Re-run needed before quoting assessor numbers:** `no-revisit` has never been scored against a
model, and every existing `AS-CONTROL` figure predates this prompt.

## ✅ Broken-code sessions always offer `unlock_editor`; four persona prompt gaps closed (2026-07-30)

Both changes come out of the exercise-persona eval's five-model comparison
(`.scratch/model_assessments/`, runs 08/11/12/13/15 — gitignored). Branch
`fix/broken-code-unlock-editor`.

**The bug (`6f1fcb1`).** `handlers/broken_code.py` gated *both* its tools on
`_has_hidden_test_tool`, which requires the exercise to carry `hidden_tests`. Without them the
handler fell through to a plain `complete()` call passing no tools at all — and `unlock_editor`
is the only unlock path in the codebase. A manager authoring a broken-code exercise without
hidden tests created a session the student could never edit or run: they diagnose correctly,
the coach says "go ahead", and the editor stays locked with no recovery. The tool list is now
built per session (`tools_for_session`), always via `complete_with_tools`; only
`run_hidden_tests` stays gated. Regression tests cover `hidden_tests=None` and `""`.

**The prompt edits (`32d9175`).** Each targets a failure measured across five models, and the
measurement is what decided which ones to make — three candidates were *dropped* because the
fifth model showed they were model-specific rather than prompt-level.

- `broken_code_persona.md`: the diagnosis form is a **gate, not a channel**. Confirming a
  chat-typed diagnosis fired 15/15 and the editor was unlocked on one in 10/15; the prompt had
  only described the form as how a diagnosis "arrives". Also: a working fix that takes a
  different route than the answer key is accepted as-is.
- `assessor_persona.md`: submitting is **two messages a minute apart**. Every
  `submit_for_assessment` call in the dataset (17/17) sent nothing alongside the tool call,
  leaving the student on a blank screen while the grading pipeline runs. Also: the no-teaching
  rule now explicitly survives submission.
- `pair_coder_driver_persona.md`: the no-code rule pointed at a `code` field the driver does
  not have (`handlers/pair.py` passes `output_config` only in navigator mode), so it forbade
  something structurally impossible while ignoring fenced code in the message — the one channel
  a driver can actually leak through.
- `student_persona.md`: dropped the instruction to report terminal output. The app auto-runs
  emitted code and the real output goes to the TA, so the persona was being invited to narrate
  a run it never performed.

**These edits invalidate the eval baseline** for the broken-code, assessor, driver and student
personas. `git_commit` is recorded per output so affected cells are detectable, but those
personas must be re-run before their numbers are compared against the existing runs.

## ✅ TA office-hours topics collapse to a summary header (2026-07-28)

Writing a TA exercise meant scrolling a form that grew by a screenful per topic — a question, the
entire objective/criteria tree, and an answer list, repeated per topic. Three topics, which is a
typical exercise, was unmanageable.

Each topic now collapses to a one-line header and only one is expanded at a time. Tabs were
considered and rejected: they break the existing move-up/move-down reordering (renumbering the thing
you just moved), can't identify a topic in a label without growing unusably wide, and hide the topic
set behind the one being edited — but authoring TA topics is a comparison task, since topics should
target distinct objectives.

- **The header identifies the topic**: number, then the first non-blank line of the question with a
  `…` when more follows (`lib/taTopicSummary.ts` — trailing blank lines don't count as "more"). CSS
  clips whatever still overflows the column, so the headline holds one line at any panel width.
- **Coverage counts sit in the header** — "1 objective · 2 expected answers" — so a manager can audit
  what each topic targets without expanding anything. That is what makes collapsing safe rather than
  merely tidy.
- **Incomplete topics say what they're missing** ("⚠ needs question, objectives"). There is no
  save-time validation on TA topics, so this is the only completeness signal.
- **Reorder and remove moved into the header**, so shuffling topics never requires expanding them.
- **Open-state rules**: a lone topic is expanded (a single collapsed row reads as a broken form), a
  multi-topic exercise opens fully collapsed as an overview, and a newly added topic opens ready to
  type in. Collapsed bodies unmount; topic data lives in `taForm`, so saving is unaffected.

## ✅ The objectives markdown copy is what the panel is showing (2026-07-28)

The copy honoured only the excluded toggle: filter to writes/implements criteria, copy, and you got
the unfiltered module back. A document that contradicts the screen it was taken from is worse than
no document. The copy now carries **every** filter — excluded, gaps-only and verb — plus the
targeting-exercise toggle.

- **`objectivesToMarkdown` is now a pure renderer.** It takes resolved `TargetingState`s and the
  exact objectives/criteria to print, and decides nothing about inclusion. Filtering lives in one
  place (the panel's `visible` list, which also feeds the render), so the two cannot drift.
- **That refactor fixes a latent bug**, not just a duplication risk: the old function re-derived an
  objective's rolled-up state from whatever criteria it was handed, so a filtered list could flip a
  *partially* targeted objective to "untargeted" (`gaps >= criteriaCount`). States are now computed
  over the whole criterion set and passed in, so filtering can never change what an objective claims.
- **Targeting exercises** render as `Targeted by: <titles>`, or `_No exercise targets this yet._` so
  a bare gap says so rather than going silent. Omitted entirely when the toggle is off.
- **Copy is disabled when the filters leave nothing**, since an empty document would misreport the
  module rather than the filter.
- `CourseConfigView`'s "Copy as Markdown" resolves its own states from coverage at the call site. It
  has no filters, so it still exports the whole module.

## ✅ Excluded objectives hidden by default in the objectives panel (2026-07-28)

Follow-up to the panel below, which listed practice-excluded objectives inline with the rest.

Excluding an objective from practice **is** the decision not to build an exercise for it — either
MIRA cannot host it (an interactive terminal, say), or it is a reach objective that exists only so
its material is indexed for the mentor to draw on when supporting students. Either way it is out of
scope for a view whose whole job is choosing what exercise to build next, so listing it there
invites work the manager has already ruled out.

- Hidden by default, behind a **"Show excluded objectives (N)"** checkbox that renders only when the
  module has any. The count answers "are there any?" without needing the click.
- Still never a gap: revealing them and then ticking "Gaps only" drops them again.
- The markdown copy follows the same toggle — pasting ruled-out objectives into a design doc or an
  LLM chat is exactly the noise this removes. (The copy's relationship to the *other* filters was
  revised immediately afterwards; see the entry above.)
- A module whose objectives are all excluded says so, rather than "no criteria match the filters".

The form's own `ObjectivePicker` is unchanged: it already nests excluded objectives in a collapsed
"Excluded from practice (N)" sub-section, which is the same default with a different mechanism.

## ✅ Objectives reference panel on the exercise config page (2026-07-28)

Supports the "objectives first" authoring workflow: a manager picks a set of learning objectives and
designs an exercise that targets them. Reaching a module's mastery criteria from the exercise config
screen previously cost five clicks into Course Configuration, which then showed **one** objective's
criteria at a time (`expandedObjectiveId` is a single id) with a fetch per expand. The sharper
problem: the exercise **kind is chosen by tab, before any form opens**, so the moment an author
decides what shape of exercise to build is exactly the moment no objective is on screen.

- **`components/manager/ObjectivesReferencePanel.tsx`** — a read-only, docked column beside the
  exercise list, scoped by the list's existing "Filter by module" dropdown (so scoping the list and
  scoping the reference are one action). Collapsed by default to a vertical rail on the right edge;
  open/closed and width persist (`mira_objectives_panel_open`, `mira_objectives_panel_px`) via the
  house `ResizeHandle` + localStorage pattern. **Shown in every state, including with a form open** —
  the exact wording of a criterion matters as much while writing the prompt as while choosing what
  to write. Read-only on purpose: targeting is selected in the form's `ObjectivePicker`, and two
  places to express the same intent would be one too many.
- **Verb badges everywhere criteria are read.** The verb fixes the evidence floor, so it is what
  says which exercise shapes can grade a criterion — yet it was absent from the whole authoring
  surface. `VerbBadge` is extracted from `CourseConfigView` to `components/VerbBadge.tsx` (its CSS
  moved from `course-config.css` to `components.css`) and used by both.
- **Kind-fit flags.** `lib/verbFit.ts` gains `criterionKindFit(kind, mode, verb)` — the same
  `verb_kind_fit.py` rules read per-criterion instead of per-exercise. On the TA Office Hours tab
  every writes/implements and debugs/corrects criterion is dimmed and tagged "not gradable here";
  predicts/traces gets "may cap at partial". Deliberately partial: the rules only *rule out*, so no
  flag means "no known misfit", not "right kind". The navigator rule needs a mode, which only exists
  while a form is open, so it is suppressed otherwise.
- **Filters**: "Gaps only" (an excluded objective is a deliberate decision, not a gap, so it drops
  out) and a verb dropdown including `literal`. Targeting exercises are behind their own checkbox,
  off by default — exercise titles are long enough to bury the criteria they annotate.
- **`lib/objectiveMarkdown.ts` + "Copy as Markdown"** on both the new panel and the Course Config
  approved-objectives panel. Each line carries the verb and the targeting glyph, with a legend,
  since the clipboard is one-way and a bare "○" is unreadable in a doc or an LLM chat.
- **Layout**: `main` and the panel now share `.exercise-config-view__body`, a flex row. The
  `.exercise-config-view > main` rule moved to `.exercise-config-view__body > main` (the old
  child selector stopped matching) and gained `min-width: 0` so a wide card scrolls instead of
  pushing the panel off-screen.

Verified by driving the app in a browser with the API stubbed at the network layer (the backend
would not start — Docker's image store is wedged, 404ing on `mira-runner:1` the CLI still lists).
57 new tests; 1511 frontend tests pass.

## ✅ Files panel becomes a collapsible tree with its own resize border (2026-07-26)

Follow-up to the Files panel below, from reviewing it in the running app.

- **The probe was truncating at depth 2**, so a nested fixture showed `data/` and `data/2025/` with
  nothing under them — directories listed as if empty, contradicting the panel's own promise that
  files can be opened by name. `MAX_DEPTH` is now 8 and `MAX_ENTRIES` 200.
- **Collapsible tree**: `components/fileTree.ts` (`buildFileTree`) turns the backend's flat relative
  paths into nodes; the panel renders them recursively, each directory an independent toggle that
  hides its whole subtree. Files show as basenames, since the hierarchy carries the path. Every row
  is one grid (`display: contents`) with a fixed-width caret slot, so names, sizes and notes hold
  their columns and a file's name lines up with its sibling directories'.
- **The header count now counts files**, not entries — directories are structure, not content.
- **The how-to-open hint moved into a header tooltip**, freeing the body for the listing itself.
- **Own resize border**: `hooks/useFilesPanelHeight.ts` gives the panel a height and a handle on the
  border it shares with the terminal. The two trade height across it, so the code editor above never
  moves; the chat divider still resizes the whole column as one. Both heights persist.
- **Scrolls internally**: the listing lives in one `overflow-y: auto` body, so a long tree scrolls
  inside the panel instead of pushing it past the viewport.

Verified by driving the app: dragging the new border 90 px grew Files by 92 and shrank the terminal
by 92 with the code panel unchanged, and the chat divider still moved all four panels together.

## ✅ Students (and personas) get a real Files panel for the sandbox working directory (2026-07-26)

Authors were documenting an exercise's files by hand — an `ls` listing in a comment atop the code
panel — because nothing in the UI showed what the sandbox actually contained. The code panel is the
wrong home for it (the navigator persona rewrites the buffer; in broken code the panel is the
artifact under study), and the description modal is worse (two clicks per glance, and the pair
persona's restatement trains students to skip it). So the listing is now derived and shown in its
own panel.

- **Derived listing (backend)**: `execution/sandbox_listing.py` runs a marker-delimited python probe
  inside the exercise's own sandbox — same cwd, same mounted data files, same `before_script` — and
  reports the working directory (depth 2, 60 entries max). It returns `None`, never an empty list,
  when the listing can't be established, so "unknown" and "empty" stay distinguishable.
- **Cached at authoring time**: `exercise/sandbox_files_service.py` stores it in the new
  `exercise_sandbox_listings` table against a fingerprint of `before_script` + data-file hashes.
  With no setup script the listing *is* the uploaded files, so that case costs no container run.
  Refreshed on exercise create/update, test-draft upsert, and data-file upload/delete — always
  best-effort, so a failing script records `status='unknown'` instead of breaking a save.
- **HTTP**: `GET /exercises/{id}/sandbox-files` (student + manager, visibility-gated),
  `PUT .../notes` (per-file purpose lines), `POST .../refresh` (force a re-probe).
- **Persona prompts**: a `{sandbox_files}` block in the pair driver/navigator and broken-code
  templates, read once at join time (never on a turn). Deliberately *not* privileged like
  `<hidden_tests>` — the block says the student sees the same list, or the persona hedges around
  files it can see.
- **Student Files panel**: `ExerciseDataFileList` now reads the derived listing (uploaded *and*
  setup-generated), styled as a sibling panel of the terminal with a counted collapsible header,
  per-file notes, and an `open("…")` hint; wired into pair coding, broken code, and TA office hours.
- **Author preview**: `SandboxFilesSection` in the exercise editor shows the same listing, labels
  each entry uploaded / from setup script, takes the notes, and warns rather than claiming "empty"
  when the probe failed.
- **Predict-and-run is excluded on purpose**: its setup script is per-snippet and hidden from the
  student by design, so a working-directory listing would leak the contrivance the prediction rests
  on. Test-out has no exercise to list.

Verified against the real app (isolated backend + vite + Docker sandbox): a setup script seeding
`sales.csv`, `run_date.txt` and `archive/2025.csv` appeared correctly in both panels.

## ✅ Publish readiness becomes read-only; untargeted criteria now block publishing (2026-07-25)

Two linked changes to the course-config publish surface: exclusion moves to where objectives are
edited, and the publish gate stops passing objectives that can never be fully mastered.

- **"Exclude from practice" moved out of Publish readiness** into the Approved objectives tab,
  beside Edit. The two buttons are now **Edit** / **Exclude** (flipping to **Un-exclude**), each
  wrapped in a `Tooltip` ("make changes to the objective" / "mark the objective as not planned for
  exercises"). Unlike the old readiness button, Exclude shows on covered objectives too — it is a
  property of the objective, not a publish-gate patch. Publish readiness is now purely a report.
- **New `partly_covered` coverage status (backend)**: an objective whose exercises leave a mastery
  criterion untargeted. It joins `needs_attention` in the new `BLOCKING_COVERAGE_STATUSES`, so
  publish is now refused for it — previously an untargeted criterion was a warning only, even
  though the code already described it as a *permanent* mastery blocker. Exclusion still outranks
  it (an excluded objective is expected to have untargeted criteria). The publish 409 gained a
  per-objective `reason` (`no_exercises` / `untargeted_criteria`) and `module_id`.
- **`ObjectiveCoverage.needs_attention` removed** from `course_repository.py`: the blocking rule now
  needs mastery criteria, which that dataclass does not carry, so keeping a property with the old
  half-rule under the old name was a drift trap. `_coverage_entry` in `course/routes.py` owns it.
- **Readiness labels**: "Needs attention" → **"No exercises"**; new "Partly covered — <exercises>"
  in amber. The header badge is now **module**-scoped ("Module ready" / "Module not ready") — it
  previously read course-wide `coverage.ready` directly under a module-scoped heading, so a clean
  module could show "Not ready".
- **Publish button** stays disabled when the course isn't ready (unchanged by request), but its
  tooltip now names the modules holding it up instead of restating the rule.
- **Module readiness dot** is a sized 14px circle instead of a 10px `●` glyph (~5px of ink).

Behaviour deliberately left alone: a run already published stays published when a module with
blocking issues is added afterwards (only **Re-publish** is blocked). Note `published` gates very
little — its one consumer is `_resolve_course_run_slug`, which uses it to pick which run to show a
student with no evidence yet; content visibility runs off per-item availability windows.

Also verified: **objectives with no module cannot exist** (`module_id` is `NOT NULL`, the create
route requires it, candidate approval 400s without one, import KeyErrors, module deletion deletes
its objectives). The view's synthetic "Unassigned objectives" group is therefore unreachable — left
in place, but a candidate for removal along with the `module_id: number | null` frontend type.

Backend `pytest` green (2173 passed; the one `test_lti_routes` teardown error is a pre-existing
Docker container-cleanup flake). Frontend suite green (1428 tests), `tsc --noEmit` and lint clean.

## ✅ Candidate objectives: scope "Other findings" to the module and collapse it (2026-07-25)

The Candidate Objectives tab is module-scoped everywhere except its trailing "Other findings"
block, which listed the reconciliation findings for the *whole course run* — so a manager working
Week 1 saw orphaned findings from every other module's extraction. Frontend only; the backend
already scopes findings by module (`GET /courses/{slug}/objective-candidates/findings?module_id=`),
but the view fetches them course-wide once per course load, so the fix is a client-side derivation
rather than a refetch on every module click.

- **New `moduleFindings` memo** in `CourseConfigView`. Findings carry the `audit_log_id` of the
  extraction run they came from, and an extraction run is per-module, so the memo builds the set of
  audit-log ids belonging to the selected module's candidates (**any status** — a finding still
  applies after its candidate is approved or rejected) and filters findings to that set. This
  mirrors exactly what the backend's `module_id` query param does.
- **Both consumers now use it**: the per-candidate `ReconciliationBadge` list (previously matched
  `unified_slug` against the course-wide pool, so a slug shared across modules could pull in a
  foreign module's badge) and the "Other findings" orphan block.
- **"Other findings" is a `<details>`**, collapsed by default, with the orphan count as a chip in
  the summary — same `<details>/<summary>` pattern as the must-cover `SeedEditor` above it.

Two new tests in `CourseConfigView.test.tsx` cover the module scoping (findings follow the module
selection) and the empty case (the block disappears entirely when the module has no orphans). Full
frontend suite green (1425 tests), `tsc --noEmit` clean.

## ✅ Why-use-MIRA chatbot scene: hold the scroll, proceed on click (2026-07-25)

Two fixes to the prologue's "generic chatbot" scene, both about not snatching the answer away
from a visitor who is still reading it. Frontend only.

- **The landing answer no longer moves the viewport.** `TourChatbotView` drove `MessageList` in
  `stickToBottom` mode, so the moment the wall-of-text answer landed the view snapped to its
  bottom — past the end of the prompt *and* the start of the reply. New `holdScroll` prop on
  `MessageList` (takes precedence over `stickToBottom`): the effect returns before anchoring,
  tail-runway reservation, and bottom-chasing, so nothing but the reader moves the scroll. The
  chatbot view is its only caller; live sessions and the other tour views are untouched.
- **The reflection modal is now visitor-triggered.** `why-chatbot` used to advance on playback
  completion after a 5 s hold, dropping *"So… did you learn it?"* over the answer. New
  `{ on: 'proceed' }` advance kind: `TourController` renders a **Proceed** chip beside the Exit
  chip (both now in a `.tour-chip-row` corner rail) and the step highlights it via
  `data-tour-id="tour-proceed"`, so the usual spotlight ring draws the eye. The script's trailing
  pause is gone and the view no longer passes `onDone`, so the scene simply stops on the answer.
- **Spotlight callouts flip above a target with no room below.** The "Click here to continue"
  callout was hard-coded to `holeBottom + 8`; on a chip pinned 20 px from the bottom of the window
  that put it off-screen. `TourSpotlight` now measures the callout's height alongside its width
  and places it above the ring when it doesn't fit beneath.

Full frontend suite green (1423 tests), `tsc --noEmit` clean.

## ✅ Approved-objective row layout + remove slugs from the manager UI (2026-07-24)

Two UI fixes. Frontend only — no backend change was needed (see below).

- **Approved objectives rows no longer squeeze the name.** Every child of `.record-row` was
  `flex: 0 1 auto`, so once the chips/buttons overflowed, the label button — the only item that
  could shrink meaningfully — collapsed to its `min-content` width and wrapped one or two words
  per line. The row is now `[Edit objective] [caret + ● + label] [id] [×]`: Edit leads (so the
  edit buttons form a single left column down the list), the label button is `flex: 1 1 auto;
  min-width: 0`, and the chips/buttons are pinned `flex: 0 0 auto; white-space: nowrap`.
- **Targeting glyph is 1.5× larger** (`.criterion-target__glyph` `0.85em` → `1.28em`), applied
  everywhere the indicator is used — the course-config panel and the exercise-authoring objective
  picker encode the same state, so they stay identical. `.criterion-target` switched to
  `align-items: center`; at the larger size a baseline-aligned disc rides high.
- **Slugs removed from the manager UI.** Slugs are *not* dead data — they're REST path segments,
  the identifier exercises store their objective targeting under (`objective_ids_json` holds
  slugs), the LLM-facing id in the summarizer/indexing/digest pipelines, and course-package
  identity. What went was their *display*: the `slug:` chips (objectives, materials, assignments,
  modules, course summary, coverage panel, visibility/mentor-preview debug panels), all eight
  "URL slug: `…`" previews under the create forms, and the `(slug)` parenthetical in the summary
  detail modal. Slug→label/title swaps where the slug was the only name shown: ReportingView's
  eight "Objective" columns (via a new `displayObjectiveName` in `reporting/shared.tsx`), the
  exercise-card `Objectives:` line, the digest `assesses:` line, summary/span source material, and
  the force-reindex confirmation. New `objectiveLabelBySlug` / `materialTitleBySlug` memos do the
  resolution; `ExerciseConfigView` keeps `filterObjectives` from the course detail it already
  fetches for the list filter (no extra request).
- **Kept deliberately:** the editable objective/candidate/exercise slug fields — the backend
  returns *"Objective slug already exists. Rename to a unique slug."* (409), so removing them
  would leave a manager unable to resolve a collision — and CoursePackagesView, where the slug
  *is* the package's identity.

No backend change: `_objective_identity` already puts `objective_label` on every analytics row
that the UI renders, and `per_exercise_criteria`'s slug was never displayed.

Full frontend suite green (1416 tests); backend unchanged and green apart from the known
`test_lti_routes` Docker-teardown flake.

Two follow-ups after the user checked the rendered page:

- **The row fix alone did not unwrap the name.** `.record-row__expand > span` was a bare selector
  written for the disclosure caret, but `TargetingIndicator`'s wrapper is a sibling span inside the
  same button — so the name carried `width: 1ch` and only stayed legible because `min-width: auto`
  floors a flex item at its longest word. That floor *was* the wrap. Widening the row moved
  `id`/`×` right but could not help an element whose width was specified. The caret now carries
  `.record-row__caret` and the rule targets it. The leaked `font-size: 11px` was also what the
  glyph sized its `em` against, so `.record-row__expand` pins `13px` (matching `.record-row
  strong`) to keep the glyph consistent with the criteria list.
- **`practice_excluded` objectives showed a red empty circle** — a coverage gap indistinguishable
  from a real one, though nothing is *meant* to target them. Pre-existing (the targeting lib was
  untouched by this work); the bigger glyph just made it visible. `TargetingState` gained
  `excluded`: a muted dash, deliberately off the filled/half/empty ramp because it answers a
  different question. Threaded via an optional 4th arg on `objectiveTargetingState`/`criterionState`
  through the objective rows, their criteria, and the exercise-authoring picker.

## ✅ Module-review quality pass: practice-excluded scoping, review clarity, sandbox snapshot (2026-07-24)

Eight changes prompted by review of a test module (`.scratch/db_backup.sqlite`). Confirmed first
that completion targeting (`completion_criterion_uids`) drives only exercise *completion*, never
mastery scoring — the AI reviewer had hallucinated a "won't be credited" wiring gap. Grouped commits:

- **practice_excluded is now honored as "reference-only" everywhere.** (1) Summarizer
  `_tiered_objectives_for_exercise` no longer pulls practice-excluded objectives into an exercise's
  *secondary* evidence scope — previously a student could accrue mastery/misconception events for a
  taught-but-not-assessed topic. (2) Module-review `criterion_lint` skips excluded objectives
  (their `material_support` check still runs — indexed material support is why they're kept).
  (3) Mentor `get_objectives_overview` now returns a separate `reference_topics` bucket
  (`build_reference_topics`) so the mentor can advise on excluded topics without recommending them.
- **AI review clarity.** `review_exercise_evidence.md` gained a "completion is a separate axis"
  section (stop the hallucinated scoring claims) and an audience/style section (write for managers;
  criterion labels not `crit_<hash>` in prose; no internal field names). `verb_evidence_standards.md`
  now distinguishes a persona *hint* (student still authors → full credit) from the persona
  *supplying the answer* (copy/echo → capped) — the `ls`-nudge judgment call.
- **UID→label safety net.** `_substitute_criterion_labels` rewrites any raw `crit_<hash>` the model
  still leaks in `explanation`/`proposed_resolution` into the quoted label (run-wide map from
  `_ReviewContext.criterion_label_by_uid`); unknown uids left untouched.
- **New `dangling_reference` deterministic check.** Flags exercises whose targeting/completion JSON
  points at deleted objectives or regenerated criterion uids (silently filtered everywhere else),
  and completion criteria the exercise doesn't target. No auto-fix: stripping a stale uid from a
  per-objective subset can flip `[stale]`→`[]` = "all criteria" and silently widen scope.
- **New `sandbox_setup` check + AI sandbox snapshot.** `ModuleReviewService` now takes a `runner` +
  `file_store` (wired after the runner in `server.py`). Per exercise with a before-script/data files,
  it mounts data + runs the before-script once (`_sandbox_snapshot`, reusing the live-session runner
  path and the existing `SETUP_FAILED_MARKER`), emits a high finding if setup fails, and feeds the
  resulting file tree + `before_script` + filenames into the `review_exercise_evidence` input so the
  reviewer can catch description/data mismatches. Snapshot cached on `_ReviewContext` (run once,
  reused by the AI check). Export order + frontend check chips updated for both new checks.

All backend + frontend module-review/summarizer/mentor tests pass (one unrelated Docker-teardown
flake in `test_lti_routes` passes in isolation).

## ✅ Fix module-review crash on NULL exercise_uid + de-duplicate lint "proposed resolution" (2026-07-23)

A module review crashed with `TypeError: sequence item 0: expected str instance, NoneType found`
in `compute_fingerprint`. Root cause was a data defect, not a fingerprint bug: `exercises.exercise_uid`
is nullable and the manager create route (`create_exercise`) never assigned one, so UI-created
exercises had `exercise_uid = NULL`. The review pipeline keys suppressions, one-click fixes, audit
entity ids, and display refs on that uid, so a NULL crashed the fingerprint (and silently broke
suppression/fixes even when it didn't crash).

- **Guarantee every exercise has a uid.** `ExerciseRepository.create()` now mints
  `exercise_{uuid4().hex}` when none is passed (imports still supply their own); `create_user_exercise`
  now sets one too. Added `new_exercise_uid()` helper.
- **Backfill legacy rows.** `SqliteRepository._backfill_exercise_uids()` (run in `_post_connect_setup`)
  assigns a uid to any existing `exercise_uid IS NULL` row.
- **Fail loud, not cryptic.** `compute_fingerprint` now raises a clear `ValueError` on a `None` uid
  instead of blowing up inside `sorted`/`join`.
- **Lint "proposed resolution" de-dup.** Several deterministic lints passed the same text as both
  `explanation` and `proposed_resolution`, so the panel rendered the identical paragraph twice. Added
  an equality guard in `_emit` (nulls `proposed_resolution` when it equals the explanation) and dropped
  the duplicating passes at the objective-lint, fix-less criterion-lint, and verb_kind_fit sites.
  Resolutions that add information (one-click fixes, orphan/coverage guidance) are unchanged. Did not
  delegate these to the AI review — the deterministic messages already state the fix; AI-authored
  resolutions stay confined to the `exercise_evidence` finding.

Also confirmed (no change needed): every pipeline LLM worker already stashes the raw response body
before parsing and persists it to the audit log on both `ValidationError` and generic failure
(summarizer, assignment digest, material indexing, objective extraction, module review) — the
crash above was post-parse, so its body was already captured in a `status="succeeded"` audit row.

Tests: fingerprint None-uid guard; create auto-assigns/keeps/uniquifies uid + create_user_exercise
uid; verb_kind_fit and compound-lint findings carry no duplicate `proposed_resolution`. Full backend
suite green (one unrelated pre-existing Docker-teardown flake in `test_lti_routes.py`).

## ✅ Exercise-config form stashes unsaved edits per-exercise, offers restore on reopen (2026-07-23)

A manager reported losing a manager prompt they'd written for a pair-coding exercise after editing
a targeted learning objective — the prompt appeared erased. (The DB copy was unrecoverable: no
backup, WAL, or audit record held it.) Hardened the existing localStorage form-snapshot in
`ExerciseConfigView` into a genuine loss-prevention stash so unsaved work survives interruptions
(reload, navigate-away to a test session, idle logout — `clearToken` already leaves the stash key
alone).

Changes (all client-side, no schema/backend):
- **Per-exercise keying.** Replaced the single-slot `mira:exercise-config-form:v2` snapshot with a
  per-form store: each form under `…:v3:entry:<id|'new'>` plus a tiny `…:v3:active` pointer naming
  the form open at the last write (drives navigate-away auto-restore). Editing one exercise no
  longer clobbers another's unsaved stash. Per-form keys also keep the hot path (persist on every
  keystroke) a single small write, not a read-modify-write of one big blob.
- **Stop clearing on open.** `openEdit` no longer discards the stash. Reopening an exercise that has
  an unresolved stash shows a non-destructive banner ("You have unsaved changes… the saved version
  is shown below") with **Restore unsaved changes** / **Discard**. The snapshot effect is suspended
  while the offer is pending so loading the server copy can't overwrite the stash first.
- **Clear only on resolution.** The stash is dropped on successful save, explicit Cancel, and
  explicit Discard. A fresh "New exercise" drops the `'new'` stash.
- Tracks `editBaseUpdatedAt` (the exercise version the edit branched from) in each entry for the
  banner's age line.

Tests: 5 new (`ExerciseConfigView — unsaved-changes stash`): restore-on-reopen (+ proves the server
load doesn't clobber the offered stash), discard, navigate-away auto-restore without banner,
per-exercise isolation, save clears the stash. Added a file-level `beforeEach(localStorage.clear())`
since forms now auto-restore across mounts (would otherwise bleed between tests). Typecheck clean.
Note: two broken-code CodeMirror tests flake at the 5s default timeout under full-suite contention —
**pre-existing** (confirmed the same timeout on `main` via stash), unrelated to this change; they
pass comfortably (3.3–3.8s) when the file runs alone.

## ✅ "Run hidden tests" diagnostic now mounts saved-exercise data files (2026-07-22)

A manager uploaded data files to a pair-coding exercise and used **Run hidden tests** (the control
the field help points to for verifying a setup script end to end) to confirm the files loaded — but
got file-not-found, even after saving. Traced to the diagnostic's endpoint:

- The pair-coding **Run hidden tests** button posts to `/exercises/debug/hidden-tests`, the *ad-hoc*
  endpoint `debug_hidden_tests_adhoc`, which never accepted an exercise id and called
  `_run_hidden_tests_debug` with `exercise=None`. `build_run_kwargs(None, …)` returns no
  `data_files`, so `/sandbox/data` was empty regardless of save state. (The sibling
  **predict-run-snippet** diagnostic already forwarded `exercise_id` and mounted files correctly;
  the live pair-coder path and saved-exercise `/{id}/debug/hidden-tests` also mount them.)

Fix mirrors the snippet path: `AdhocHiddenTestsDebugBody` gains an optional `exercise_id`;
`debug_hidden_tests_adhoc` looks the exercise up (404 if unknown) and threads it into
`_run_hidden_tests_debug` so its files + resource overrides mount while the editor's `before_script`
still wins. Frontend `runHiddenTestsDebug` sends `exercise_id: editingId` when editing a saved
exercise (omitted while creating). Data-files help text now notes the exercise must be saved (and
files uploaded) before they're available to the diagnostics.

Confirmed data-file mounting is safe from `rm`: files are **copied** into the container's writable
overlay via `put_archive` (mode 0o666), not bind-mounted; the container is destroyed after every
single run, so setup/student `rm`/overwrite only touches the throwaway copy — the canonical host
file is never affected.

Tests: 3 new backend (ad-hoc mounts saved-exercise files with `exercise_id`; mounts none without
it; 404 on unknown id) + 2 frontend assertions (`exercise_id` present when editing, absent when
creating). Full backend suite green (2154 passed; one unrelated flaky LTI teardown error that
passes in isolation); frontend config + data-files suites green; frontend build clean.

## ✅ Bash exercises with no starter code ran as Python (2026-07-22)

A pair-coding exercise configured as Bash executed the student's code through `python3` and
reported a syntax error. Traced from a live test session (`pair-SAP-_hS16P_QNheCV4d4hg`, exercise
11 — the test draft of `storing-and-organizing-command-outputs`): the exercise row said
`starter_code_language = 'bash'`, but the session's `code_snapshot_language` was `python`.

Root cause was a two-part chain, both parts of which are now fixed:

- **The editor language only ever arrives via `code_update`,** and `on_join` in
  [chat_service.py](backend/src/mira/orchestration/chat_service.py#L497-L517) guarded that branch
  on `exercise.starter_code` being non-empty. With a blank starter no message was sent, so the
  client kept its hardcoded `useState<Language>('python')` default
  ([PairCodingView.tsx:101](frontend/src/views/PairCodingView.tsx#L101)). The guard is now
  `elif exercise:`, sending `starter_code or ""` — the message exists to carry the language, not
  just the code.
- **`on_run_code` trusted the client's `language` field verbatim,** so the stale `python` was
  passed straight to the runner and persisted as the session snapshot (making it sticky across
  reconnects). New `_run_language` helper resolves it from the exercise instead; the client's value
  is a hint, used only when the session has no exercise (code playground) or the exercise declares
  no language. This also closes the hole for a non-UI WebSocket client.

Only exercises 10/11 were affected — every other Bash exercise in the dev DB has starter code, so
the first branch masked the second. No DB edits were made.

Tests: 3 new backend tests (blank-starter join emits bash + `solution.sh`; blank-starter join
defaults to python; run overrides a mismatched client language) plus 2 regression guards for the
fallback paths. One existing test asserted the old "no `code_update` when starter is None"
behavior and was rewritten. Backend 2151 passed; frontend 1404 passed (unchanged — the client
already reacted to `code_update` correctly). The pre-existing `test_lti_routes` Docker teardown
error reproduces on a stashed tree.

## ✅ Exercise "About" modal renders its description as markdown (2026-07-22)

The About modal dumped the raw description into a single `<p>`, so a manager writing anything
structured — steps, a code sample, headings — got one unstyled run-on paragraph. The authoring
field was already a `<textarea>`, so the newlines existed; only the render discarded them.

- **New shared [ExerciseDescriptionModal.tsx](frontend/src/components/ExerciseDescriptionModal.tsx)**
  rendering through the existing `renderMarkdown` (marked + DOMPurify) used by help and chat, so
  descriptions inherit the same sanitization and link handling rather than a second markdown path.
- **Replaced four byte-identical copies** of the inline modal in [BrokenCodeView.tsx](frontend/src/views/BrokenCodeView.tsx),
  [OfficeHoursView.tsx](frontend/src/views/OfficeHoursView.tsx), [PairCodingView.tsx](frontend/src/views/PairCodingView.tsx)
  and [PredictRunView.tsx](frontend/src/views/PredictRunView.tsx); each view's now-unused
  `useBackdropClose` wiring went with them (the hook moved inside the component).
- **Code fences, blockquotes and `hr` added to `.help-content`** in [help.css](frontend/src/styles/help.css) —
  it styled inline `code` but never `pre`, so a fence would previously have rendered with
  inline-code chrome around the whole block. Benefits the help page and modal too.
- **Told managers the capability exists** via a `HelpIcon` on the Description field in
  [ExerciseConfigView.tsx](frontend/src/views/ExerciseConfigView.tsx) — the feature is invisible
  otherwise. This changed the field's accessible name to "Description Help", so one existing
  `getByLabelText(/^description$/i)` query was relaxed to `/^description/i`.

Tests: 9 new component tests (headings, lists, fences, inline spans, script-tag sanitization,
close/backdrop behavior) plus an OfficeHoursView integration test asserting the markdown reaches
the live modal. Full frontend suite 1404 passed; `tsc -b` clean; lint unchanged from baseline
(35 pre-existing problems, verified against a stashed tree).

## ✅ Lint verb/label conflicts for vocabulary verbs, not just the literal case (2026-07-22)

Follow-up to the autoselection fix below: with the editor no longer *creating* mismatches, the
existing ones still needed catching, and module review couldn't see them. Deterministic lint —
no LLM pass; the LLM's judgement here would be redundant with `infer_verb`.

- **New `verb_label_conflict` warning** in [criterion_lint.py](backend/src/mira/course/criterion_lint.py).
  `verb_label_mismatch` was gated on `verb == LITERAL_VERB`, so `states_defines` against a label
  reading "Student predicts…" produced nothing. Fires only when the label leads with a
  *recognised* verb of a different class — an unrecognised lead infers `literal` and says nothing
  about intent, so inference's conservatism is preserved and the check stays high-precision.
- **Wired to the existing `set_criterion_verb` one-click fix**, which required relaxing its
  precondition ([module_review_fixes.py](backend/src/mira/course/module_review_fixes.py)) from
  "verb is still `literal`" to "verb is unchanged from the snapshot". Written as
  `normalize_verb(payload.get("expected_verb"))`, so a legacy payload with no `expected_verb`
  normalizes to `literal` and reproduces the old precondition byte-for-byte.
- **Distinct code, not a reuse of `verb_label_mismatch`**, because the suppression fingerprint is
  `(check_code, uids, salient=warning_code)` and criterion_uid survives edits — sharing the code
  would let an accepted literal-mismatch finding mask a later conflict on the same criterion.
- Manager-facing rule documented in [authoring-learning-objectives.md](docs/authoring-learning-objectives.md).

Tests: 5 lint cases (including precedence over `internal_state_verb` and the no-inferrable-lead
non-firing case), 2 fix-precondition cases, 1 review-service case asserting the fix payload
snapshots the real verb. Full backend suite 2147 passed (the `test_lti_routes` teardown ERROR is
pre-existing — reproduced on a stashed tree).

## ✅ Criterion verb re-infers when a label edit rewrites the main verb (2026-07-22)

Reported from testing: replacing the main verb of an approved objective's mastery criterion left
the Verb select on its old value, so the written criterion and the structured verb silently
diverged.

Cause was the "manual override" guard shared by both criterion editors in
[CourseConfigView.tsx](frontend/src/views/CourseConfigView.tsx): it re-inferred only while the
stored verb still equalled `inferVerb(oldLabel)`. That holds for a criterion typed from empty
(hence authoring *feels* automatic) but rarely for one whose verb came from the extraction
pipeline or a manager's pick — so for existing criteria the guard was effectively always off.

Replaced with `syncVerbToLabel(prevLabel, prevVerb, nextLabel)` in
[verbs.ts](frontend/src/lib/verbs.ts), which keys off the **inference delta**: if the label edit
moves `inferVerb`, adopt the new class; otherwise keep the stored verb (normalized). Strictly
supersedes the old rule — rewording still preserves a deliberate override, and per-keystroke
application is safe because mid-edit states that infer nothing just hold the current verb. Wired
into both the `CriterionEditor` (approved-objective create + edit) and the candidate criterion
edit row.

Tests: 6 new unit tests + a component test that reproduced the reported bug (stored
`states_defines`, label rewritten to "Predicts…", asserts both the select and the PUT body).
Full frontend suite 1394 passed; `tsc --noEmit` clean.

## ✅ Manager exercise cards tile and slim down; form actions repeat at the top (2026-07-22)

Exercise-authoring UI pass in [ExerciseConfigView.tsx](frontend/src/views/ExerciseConfigView.tsx)
and [exercise-config.css](frontend/src/styles/exercise-config.css):

- **Card slimmed to title + status + objectives + Edit/Test/Delete.** Dropped description,
  availability window, `Completion:` (the task-framing text — the thing that prompted this),
  hidden-tests note, personas and mode. Those belong in the editor, not the browse view.
- **Cards tile horizontally.** `.exercise-list` is now `repeat(auto-fill, minmax(260px, 1fr))`,
  matching the student `.card-grid`; the card is a flex column with `margin-top: auto` on the
  actions so buttons line up across a row of unequal-height tiles.
- **Save / Test exercise / Cancel repeated beside the form heading** (`.exercise-form__header`,
  `data-testid="form-header-actions"`) so a long form doesn't have to be scrolled to act on.
  The three buttons are shared React elements used by both rows, so they can't drift. "Draft
  with AI" stays at the foot only. ~23 test queries moved to `getAllByRole(...)[0]` now that the
  names are no longer unique.
- **Help text for the two persona-input fields rewritten around WHAT vs HOW.** Confirmed against
  the backend: `completion_criteria` ("Task framing for the persona") reaches the persona as a
  `Completion criteria:` line inside `<exercise_instructions>` ([prompt_context.py](backend/src/mira/orchestration/prompt_context.py)
  `criteria_block`) **and** reaches the grader as a top-level summarizer context key that drives
  `exercise_outcome` — unless ticked completion criteria override it deterministically
  ([summarizer.py](backend/src/mira/summarization/summarizer.py) `_apply_criterion_linked_completion`).
  `manager_prompt` only ever reaches the persona. The old framing help ("does NOT affect mastery
  scoring") was true but made the field sound inert; it now states the completion role and the
  precedence.

Tests: 3 new (card contents, header actions present, top Cancel closes the form). Full frontend
suite 1387 passed.

## ✅ Completion is per-attempt: session-scope the criterion rule, add the targeted-criteria fallback (2026-07-21)

Follow-up to the two-dot commit below, driven by Alan's question: should the assessed dot fill if
session 1 hit criterion A and session 2 hit B?

Investigation found the four completion paths **disagreed on scope**. Hidden tests
(`list_hidden_test_runs(conv_id=...)`), predict-run (this session's transcript) and TA topics
(this session's extraction) were all session-scoped; only `_apply_criterion_linked_completion` was
cumulative across `(user, exercise)`. So the A-then-B case filled the dot for criterion-linked
exercises and not for the other three.

Decision (Alan): completion means "did the whole thing in one attempt". Cumulative scoring lets a
student ratchet across sloppy attempts without ever demonstrating command in one sitting, and the
expected loop is attempt → find the weak spot → review → retry properly. Note an attempt is a
*conversation*: leaving and returning resumes the same conv, so only an explicit Restart
Conversation (or a version bump) starts a new one.

- `_apply_criterion_linked_completion` now reads `list_events(conv_id=conv_id)` — earlier passes
  over the same growing conversation still accumulate (incremental re-summarisation is one
  attempt); earlier *attempts* do not. **This changes manager analytics completion counts**:
  previously-completed exercises can flip back.
- `completion_summary` rewritten to match: latest-attempt scoping (popup-mentor evidence excluded
  so it can't be mistaken for the latest attempt), plus a TA roll-up across topic sessions — an
  office-hours session covers one topic, so no single session can complete a multi-topic exercise.
  Mirrors what `aggregate_state` does on the student-side axis.
- **Targeted-criteria fallback**: exercises that configure no completion definition now roll up the
  criteria their primary objectives target, instead of reporting `not_applicable`. Precedence:
  ticked criteria → per-kind signal → targeted criteria → nothing. Correction to the earlier entry
  — broken_code is *not* affected, the create route requires `hidden_tests` for that kind
  ([routes.py](backend/src/mira/exercise/routes.py) `create_exercise`); the real gap is
  **pair_coding without hidden tests**. `not_applicable` now means custom/mentor-created exercises
  with no objectives at all.
- **Session Summary** on every card's menu (`latest_conv_id` on the list item → `EvidenceModal`
  with `source="self"`, summary tab). The existing Session Debrief stays TA-only; its content is
  already deterministic (no LLM), and the summary's "Exercise Outcome / Rationale" section already
  carries the sentence explaining a partial dot, so no new pipeline output was added.

Tests: 27 pure-function (rewritten), 8 route, 2 new pipeline scoping tests, 3 new list-view tests.
Full suites green (backend 2140, frontend 1384, tsc clean). Still not eyeballed in a browser.

## ✅ Split the exercise-card completion signal into two dots: student claim vs assessed criteria (2026-07-21)

Investigation first (Alan's question): were the student's "I'm finished" choice and the
summarizer's completion verdict competing over one badge? **They weren't — one of them was
invisible.** The card badge rendered only `aggregate_state`, whose inputs are all student-side
(`manual_status` from the Set Status menu wins outright, else the session-written `status` that
`end_session` sets from the leave modal). The summarizer's `exercise_outcome` was persisted into
evidence `source_json` and read *only* by manager analytics — nothing student-facing touched it.

Also confirmed: completion criteria are **not** assessed for every exercise. Four separate paths
(`_normalize_ta_topic_completion`, `_normalize_exercise_outcome_by_kind`,
`_normalize_predict_run_completion`, `_apply_criterion_linked_completion`), each with its own
gate — a pair_coding exercise with no hidden tests and no ticked criteria has only the extractor's
unanchored narrative verdict.

Built the two-signal indicator:

- `state_aggregation.completion_summary()` — new pure roll-up of the assessed axis, mirroring the
  summarizer's precedence (criterion-linked first, since it runs last there and wins; then the
  per-kind signal read back from the persisted `exercise_outcome`). Yields
  `not_applicable | none | partial | met` + met/total counts. Exercises with no completion
  definition report `not_applicable`, never "unmet" — an always-empty dot would read as failure.
- `GET /exercises/student-list` gains a `completion` field. One batched events query per request
  plus a shared uid→criterion cache, not a query per card.
- `ProgressDots` replaces the single text badge: self dot (accent) = the student's claim, criteria
  dot (success + target ring) = the assessed verdict, shared empty/half/full geometry, per-dot
  aria-label and hover title. The target ring means colour is never the only difference.

Tests: 17 pure-function + 5 route + 9 component + 4 updated list-view. Full suites green
(backend 2126, frontend 1381). Not yet eyeballed in a browser.

**Still open** (found during the investigation, not fixed here): `manual_status` is sticky and
un-clearable from the UI — once a student picks any Set Status option the badge freezes forever,
since `aggregate_state` always prefers it and the menu offers no "Auto" item. The PATCH route
already accepts `manual_status: null`.

## ✅ Summarizer prompt: operational rewrite of the incremental "do not re-emit" rules (2026-07-21)

Closes the last defect the summarizer eval could measure. On incremental passes (non-empty
`prior_events`), both models re-emitted evidence for criteria earlier passes had already recorded
(3/3 Sonnet runs even after the attribution fixes) — inflationary duplicate events on the
timeline. Root cause: the always-on "emit one evidence item per criterion the session speaks to"
rule out-shouted the descriptive "focus on net-new signal" guidance, and prior events carry no
criterion ids to make the linkage obvious.

Fix (`extract_learning_evidence.md`, inside the `<!--section:prior_events-->` block only — zero
blast radius on non-incremental runs, the section isn't rendered there): replaced the descriptive
bullets with a per-criterion procedure — match prior events by excerpt/interpretation; already
covered with nothing later → **emit no item** (explicit override of the one-item-per-criterion
rule); covered but a later turn adds signal → emit citing only the new turn; uncovered → normal.

Verified: 3/3 Sonnet S2 runs clean (was 3/3 violated) with **no over-suppression** — every run
still emitted exactly the net-new items (correction `mastered`, endorsement cap + ledger entry).
The eval dataset now scores Sonnet + current prompt at **zero violations across all eight cells**.

## ✅ Summarizer prompt: close the two Sonnet edge quirks; Sonnet confirmed as summarizer floor (2026-07-21)

Follow-up to the attribution-rules commit below. Decision (Alan): **Haiku is dropped for
summarization** — its post-fix residuals (echo still credited `mastered` 8/10, endorsed claims
still given criterion credit 5/10 even while ledgering the misconception) are disqualifying for a
product that shows students per-criterion mastery. Since the summarizer follows the deployment-wide
tier, this means the `fast` tier is not safe where mastery scores are surfaced; `balanced` is the
floor. (Thinking on Anthropic models is unsupported in MIRA and was explicitly not tested.)

Two one-line clarifications added to `extract_learning_evidence.md` for the 1-in-10 Sonnet quirks
(never `misconception` as a criterion status; never a ledger item explaining an omission), then a
28-call Sonnet-only sweep across all eight eval cells: **0 violations in A/B/C/S1** (attribution
fixed, both quirks gone, no regressions, every ledger exactly as expected). The only remaining
defect is S2's incremental "do not re-emit" rule (3/3) — pre-existing, next candidate fix is the
operational rewrite proposed in `.scratch/haiku-summarizer-eval/PROMPTFIX-FINDINGS.md`.

## ✅ Strengthen summarizer attribution rules: echo cap + endorsement transfer (2026-07-21)

Eval-driven prompt fix to `backend/prompts/pipeline_workers/extract_learning_evidence.md`.
The 56-call summarizer eval (`.scratch/haiku-summarizer-eval/`, gitignored) found two
universal, model-independent failures: bare agreement with a persona claim credited as
`mastered` (26/26 runs), and endorsement of a wrong persona claim never transferring to the
misconception ledger (0/32). Root cause: the attribution rule's direction-neutral "not
evidence **unless** the HUMAN USER explicitly confirms…" clause licenses crediting confirmed
persona statements, and the misconception section's "not AI PERSONA confusion" blocks the
endorsement path.

Fix: new "Responding to AI PERSONA claims" rule block (bare agreement/echo → caps at
`partial`, worked example; endorsement of a wrong claim → ownership transfers, ledger
misconception + capped criterion, worked example; correction → full evidence; silence →
nothing) + an endorsement carve-out on the misconception bullet.

Verified on a 20-call A-cell rerun (results in `.scratch/.../PROMPTFIX-FINDINGS.md`):
endorsement→ledger fixed on both models (Sonnet 10/10, Haiku 8/10, from 0); echo fixed
completely on Sonnet (10/10 clean), only marginally on Haiku (2/10 clean); zero regressions
(correction still credited, ignored-error path still silent, no harshness downgrades).
Remaining Haiku echo failure + two 1/10 Sonnet quirks have proposed next steps (schema-level
`persona_stated_first` forcing + normalizer backstop) in the findings doc. No tests per
policy (prompt template change); the eval harness is the test.

**Confirmed the premise first:** `LLMRequest.reasoning_effort` is read in exactly one place —
`providers/openai_responses.py` (→ `reasoning.effort`). `providers/anthropic.py` never builds a
`thinking` param, and `providers/openai.py` deliberately sends none (the `reasoning_effort="none"`
+ tools combination is a documented dead end). So 1 of 3 providers honoured a control the System
Configuration UI presented as always-live.

Fix: make the capability a **declared, per-provider fact** rather than UI-hardcoded knowledge.

- `LLMProvider.SUPPORTS_REASONING_EFFORT` (`llm/base.py`), default `False`, `True` only on
  `OpenAIResponsesProvider`. Opt-in so a plugin that ignores the field can't misreport.
- Flows through `ProviderInfo` (`llm/registry.py`) → `ProviderInfoResponse` /
  `GET /manager/llm/providers` (`manager/config_routes.py`).
- `SystemConfigView`: when the **drafted** provider (matching how Model quality already previews
  tiers) doesn't support it, the selector renders disabled with a single "Not supported by this
  provider" option, `title="Not supported by this API type"`, an `aria-describedby` hint line
  naming the provider, and a disabled Save button. Switching providers also clears the stale
  effort "Saved." alert.
- **PATCH validation stays provider-blind on purpose**, and the lock never writes to the DB or to
  `effortDraft` — a saved `high` survives a switch to Anthropic and back.

Chose disable-with-explanation over hiding the field (a vanishing setting is its own puzzle) or a
keep-enabled warning (still lets a manager set something inert). Anthropic extended thinking was
scoped out: its thinking blocks would have to survive the persisted tool-cycle replay and the
`cache_control` breakpoints — real regression risk in live personas. Flipping the flag is the only
change needed if that's ever implemented.

TDD: 3 new backend tests (`test_llm_provider_routes.py`: per-provider flag, plugin defaults to
false, effort still writable under an unsupporting provider) + 3 new frontend tests (locked for
anthropic, unlocks on switching to a supporting provider, value preserved round-trip); the two
existing effort tests were updated to draft a supporting provider first. Red first, then green.
Backend 2104 passed (1 pre-existing docker-teardown error in `test_lti_routes.py`, unrelated and
reproducible in isolation); frontend 1370 passed; `tsc --noEmit` clean. Docs updated:
`backend/CLAUDE.md`, `llm_providers/README.md`, `_example_provider.py`.

## ✅ Auto-slug exercises + "Continue Exercise" leave-modal button (2026-07-20)

Two exercise UX tweaks, both frontend-only.

1. **Auto-generated slug.** In `ExerciseConfigView`, the Slug field now auto-fills from the exercise
   Title (via `lib/slugify`) while *creating*, and stops the moment the manager types in the slug
   field themselves (new `slugEdited` state, mirroring the existing `langOverridden` copy-down
   pattern). `openCreate` resets it false; `openEdit` sets it true (an existing exercise keeps its
   stored slug — never auto-derived over); a restored form snapshot leaves it alone. A shared
   `handleTitleChange` drives both the TA and pair/broken/predict title inputs.

2. **"Continue Exercise" button.** `TopBar`'s "Are you finished?" leave-confirmation modal gained a
   third button that just dismisses the modal (`setShowLeaveModal(false)`) and keeps the manager/
   student in the live exercise — previously both existing buttons ("Still in progress" → `onLeave`,
   "I'm finished" → `onEnd`) navigated away, with no pure cancel. `.modal-actions` is a flex row, so
   three buttons lay out fine.

**Slug uniqueness (asked): not enforced in any scope.** The `exercises.slug` column has no `UNIQUE`
constraint (schema.sql line 79 is bare `slug TEXT`), unlike modules/objectives/etc. which are
`UNIQUE(course_run_id, slug)`. `create_exercise`/`update_exercise` validate only title uniqueness
per kind, never slug, and no backend code looks an exercise up by slug (no `get_by_slug`). So today a
duplicate exercise slug — per-module, per-run, or globally — is silently allowed.

TDD: 2 new `TopBar.test.tsx` tests (button present; dismisses without leave/end) + 2 new
`ExerciseConfigView.test.tsx` tests (title→slug autofill; manual slug edit not clobbered). Red first,
then green. Full frontend suite green (1367 passed); `tsc --noEmit` clean.

## ✅ Run sandbox setup scripts under bash instead of sh (2026-07-20)

The optional per-exercise `before_script` (sandbox setup) ran under POSIX `sh` (dash on the
`python:3.12-slim` runner), so authors couldn't use bashisms like brace expansion or arrays when
contriving dummy data. Bash was already installed in the runner image and already the interpreter
for bash student code, so the switch is low-risk. In `execution/docker_runner.py`: the pooled
container command is now `["bash", "/sandbox/run.sh"]`, the setup child is `bash -c '...'`, and the
generated `run.sh` shebangs are `#!/bin/bash`. Both the setup child **and** run.sh had to move
together — bash's `export -p` emits `declare -x` lines that only bash can re-source, and the env
round-trip (`before.sh` exports → `/tmp/.mira_env` → run.sh re-imports before exec'ing the student)
would break under a dash run.sh. Existing sh-only setup scripts keep working (bash is a POSIX
superset).

Help/prompt copy that called the setup language "sh" updated to "bash": the mentor `before_script`
tool description (`tools/mentor.py`), the per-snippet route comment (`exercise/routes.py`), the
coach's setup-context code fence (`chat_service.py`), the exercise authoring guide
(`mentor/mentor_exercise_authoring_guide.md`, both mentions), and the two `ExerciseConfigView.tsx`
HelpIcon blurbs. The setup-script `CodeField`s were already `language="bash"`.

TDD: two new real-Docker behavior tests (`test_before_script_supports_bash_brace_expansion`,
`test_before_script_bash_array_env_propagates_to_student`) — red under sh (dash left the braces
literal and rejected `arr=(...)` with a syntax error), green after. Unit tests in
`test_docker_runner_unit.py` updated to expect `bash`. Full backend suite green (2101 passed; the
lone `test_lti_routes` JWKS error is the same pre-existing cross-test isolation flake — passes in
isolation) and the frontend `ExerciseConfigView`/`CodeField` suites green (69 passed).

## ✅ Scope summarizer TA topics to the session's topic (2026-07-20)

Fixes Bug 1 from `.scratch/haiku-summarizer-eval/BUG-REPORT.md`. Office-hours sessions are
per-topic (`session.topic_uid`), but `_build_learning_evidence_context` fed the extractor **every**
topic on the exercise via `exercise.ta_topics_json` — both in the top-level `ta_topics` list and
inside the `exercise` block. The extractor then evaluated a never-discussed topic's
`expected_answers`, which necessarily came back `incomplete` and dragged a *completed* session to
`in_progress` (and, when the model emitted empty excerpts for the phantom topic, crashed schema
validation). Reproduced model-independently in the eval (Sonnet 4.6 and Haiku both hit it).

Fix (bug report's Option 1 — smallest, removes the crash vector too): new
`Summarizer._scope_ta_topics(topics, topic_uid)` narrows the decoded array to the entry whose
`uid == topic_uid`. `_build_learning_evidence_context` computes the scoped list once and passes it
to **both** the top-level `ta_topics` and `_exercise_context(exercise, ta_topics=...)`, so the model
physically cannot see other topics. Non-office-hours sessions (no `topic_uid`) and a `topic_uid`
that matches nothing (data inconsistency) fall back to the full list — no silent loss of tracking.

Regression test `test_office_hours_payload_scopes_ta_topics_to_session_topic` asserts both payload
copies contain only the session topic and the roll-up reaches `completed`. Full suite green (the one
`test_lti_routes` error is a pre-existing cross-test isolation flake — passes in isolation on clean
main and with this change; unrelated to the summarizer).

Item 2 (Anthropic reasoning-effort gap) backlogged by the user — it is a capability gap, not a bug,
and orthogonal to Bug 1. Full investigation + implementation plan (per-tier-model thinking family
split, MIRA-vs-Anthropic effort vocabulary mismatch, streaming/max_tokens headroom, persona
tools+cache risk, why it was backlogged) written to `.scratch/haiku-summarizer-eval/ITEM-2-PLAN.md`
(gitignored — local working tree only).

## ✅ Status surfaces (alerts/badges/banners/buttons) work on light themes (2026-07-19)

Completes the token work below. The alert block was not an isolated case — a survey found the same
dark-only `fg / bg / border` triple hardcoded in **11 files**: alerts, `.badge--active/draft/
in-progress/finished`, `.btn-danger/in-progress/finished`, manager + student banners, topbar,
login/exercise-config error boxes, course-config criterion-warning boxes, user-management badges.
All rendered dark slabs on the four light themes. 122 usages now go through tokens.

Rather than hand-define 24 more tokens, the `*-bg` / `*-border` values are **derived once** in
`:root` via `color-mix` from the foreground token plus `--surface` (the pattern
`exercise-badge--debrief` already used). Because `--success` and `--surface` are both theme-scoped,
one definition re-resolves per theme.

**Three non-obvious constraints, all found by measuring — re-run the check before changing them:**
1. **12% tint is a ceiling, not taste.** Tinting a surface with its own foreground hue moves the two
   *together* and eats contrast. At 14% the darkest pairings fell under 4.5:1 (43 failures).
2. **Hover cannot add more hue.** The obvious `24%` hover failed nearly everywhere. Hover instead
   re-tints `--surface2`, a neighbouring neutral, keeping hue constant and shifting only luminance.
   (Tinting `--btn-hover` was also tried — it is too far from `--surface` and failed 19 checks.)
3. **Light foregrounds needed darkening** (`#1a7f37`→`#116329`, `#9a6700`→`#845306`,
   `#cf222e`→`#b3202b`, plus new `--info` `#0757ba`). The previous values sat at 4.87–5.36 on plain
   white — no headroom, so *any* tint pushed them under.

Dark `--danger` went `#f85149`→`#ff7b72`, which also removed the need for slate's `--danger`
override. Final: **0 failures** across 8 themes × 4 statuses × 4 surface contexts (plain bg, surface,
tinted bg, hover). Also fixed `chat.css` `.char-counter--limit`, which referenced a `--error` token
that was never defined anywhere.

Not converted on purpose: `code.css` (diff add/del), `terminal.css` (terminal palette) and
`chat.css` link/send-button colours reuse the same hex values for **non-status** meanings.

**Caveat: this is CSS-only, so the test suite cannot catch visual regressions.** Contrast is verified
numerically for every theme, but the 11 files were not each opened in a browser.

## ✅ Define --success / --warning / --danger as real tokens (2026-07-19)

Follow-up to the palette work below, which flagged these as *undefined* tokens used only as CSS
fallbacks. 38 usages across 5 files, and the fallbacks had drifted: success rendered as `#4a4`
(course-config, module-review), `#1a7f37` (reporting) and `#3fb950` (components) depending on the
file; danger as `#d44`, `#f85149`, `#e53e3e`; warning as `#d80`, `#d90`, `#9a6700`.

Because nothing defined the tokens, every site rendered its fallback in **every theme** — so these
colours were theme-invariant. Measured against all 8 theme backgrounds, **15 of 24 combinations
failed WCAG 4.5:1**, including all 12 light-theme ones (`#d90` warning on parchment = 2.27:1).
Defining the tokens per-theme takes that to **0 of 24 failures**.

One usage could not take the shared token. `exercise-list.css` unread badge uses the colour as a
**background behind white text**, the inverse job: `--danger` at `#f85149` leaves white at 3.35:1.
Split into a separate `--danger-solid` (dark `#da3633`, light `#cf222e`) — this also fixes the badge,
whose old `#e53e3e` was already failing at 4.13:1. **If a future status colour is used as a fill
rather than as text, it needs the same treatment; don't point it at `--danger`.**

Slate needed a `--danger` override (`#ed8796`, its existing `--del-text`) — its lighter surfaces put
the default at 4.39:1. All 38 now-dead fallbacks were stripped so the token is the single source of
truth and cannot drift again.

Not changed: `.alert--error/success/info/warning` in `components.css` hardcode both foreground *and*
a dark background (`#1a3a2a` etc.), so they render as dark boxes on the four light themes. Fixing
properly needs paired background tokens — a separate, larger pass.

## ✅ Three-state targeting indicator + CVD-accessible palette (2026-07-19)

Follow-up to the per-criterion coding below. Added a **partial** state (objective covered but some
criteria untargeted) and replaced the red/green palette after measuring it.

**Measurement (scripts kept out of the repo; method recorded here).** Simulated protanopia /
deuteranopia / tritanopia (Viénot, Brettel & Mollon 1999) and scored pairs with CIEDE2000. The old
`#3fb950` vs `#d44` scores **ΔE 2.4 under deuteranopia** (below ~10 = confusable) — the two states
were effectively one color for ~8% of male users. All 56 Okabe-Ito trios were also tested: **none**
clears both CVD separation ≥20 and WCAG contrast ≥3.0 on MIRA's themes. The best trios include
black (contrast 1.1 on `#0d1117`); Okabe-Ito assumes a white plotting background, and MIRA has 4
dark + 4 light themes. More fundamentally *no* three-hue set works — "partial" and "untargeted" are
both long-wavelength and collapse under deuteranopia (best case ΔE 3.3), and the candidates are
near-isoluminant so a lightness ramp can't rescue it either.

**Resolution — redundant encoding (WCAG 1.4.1).** An ordinal glyph is the primary channel and color
reinforces it: `●` targeted / `◐` partial / `○` untargeted. Filled→half→empty is ordinal, so it
survives every CVD type, total achromatopsia, and greyscale printing. **Do not remove the glyph and
leave color alone** — the partial/untargeted pair is not separable by hue.

New `--target-yes` / `--target-partial` / `--target-no` tokens in `tokens.css`, with light-theme
overrides in all four light themes (dark `#58a6ff`/`#d29922`/`#f85149`, light
`#0969da`/`#9a6700`/`#cf222e`). Blue-vs-warm holds at ΔE 24–35 under protan/deutan; contrast is
4.87–7.50 everywhere. Note `--success`/`--danger`/`--warning` are still *undefined* tokens used only
as CSS fallbacks, and disagree across files (success is `#3fb950`, `#4a4`, and `#1a7f37` in three
places) — worth a separate consolidation pass.

New `components/TargetingIndicator.tsx` renders glyph + label + a `visually-hidden` state label
(the glyph is `aria-hidden`, so that text is how the state reaches screen readers; kept terse
because it lands inside the row's accessible name — objective expand-button names are now
"List mutation (partially targeted)"). Also added a `.visually-hidden` utility to `components.css`,
which the codebase lacked. `objectiveTargetingState` rolls criteria up to all/some/none and defends
against a stale criterion subset leaving a "covered" objective with nothing live targeted.

Tests: 11 in `lib/criterionTargeting.test.ts`, 12 in `ObjectivePicker.test.tsx` (incl. glyph
assertions), plus the CourseConfigView panel case. Full suite: 1363 passing.

## ✅ Per-criterion exercise-targeting color coding (2026-07-19)

The exercise-creation objective picker colored *every* criterion of an objective green as soon as
a single criterion was targeted, hiding which criteria still needed an exercise. Coloring is now
per-criterion.

New shared helper `frontend/src/lib/criterionTargeting.ts` (`isCriterionTargeted` +
`criterionTargetingClass` / `criterionTargetingTitle`) derives per-criterion status from the
coverage payload the backend already returns — `covered` plus `untargeted_criteria`. Two backend
conventions it encodes: an *uncovered* objective yields `[]` (so an empty list only means "all
targeted" when covered), and an exercise targeting the whole objective (no criterion subset) also
yields `[]`, which correctly colors every criterion as targeted. **No backend change was needed.**

Applied in two places:
- `components/ObjectivePicker.tsx` — criterion labels wrapped in a colored `<span>`;
  `PickableObjective` gained `untargeted_criteria`, fed from coverage in `ExerciseConfigView`.
- `views/CourseConfigView.tsx` "Approved objectives" panel — expanded criteria now carry the same
  coding, via a new `coverageByObjectiveId` lookup. This was previously the only place to see
  objectives + criteria with no targeting status at all.

Both surfaces set a `title` giving "targeted by an exercise" / "not targeted by any exercises" on
mouseover. Styles are in `styles/components.css` (`.criterion-target--targeted/--untargeted`),
reusing the existing `--success`/`--danger` fallbacks the picker already used.

Tests: `lib/criterionTargeting.test.ts` (helper, incl. both `[]` conventions), 3 new
`ObjectivePicker.test.tsx` cases (mixed / whole-objective / uncovered), and a new
`CourseConfigView.test.tsx` case for the approved-objectives panel. Full suite: 1354 passing.

## ✅ Publish readiness: stop listing each exercise twice per objective (2026-07-19)

Every covered objective in the Publish readiness panel listed its targeting exercises twice
(e.g. `bash-command-structure` → "What is a Bash command, tar bug, tar bug, What is a Bash
command"). Root cause was in `CourseRepository.objective_coverage`: a manager test-run creates a
**test-draft clone** of an exercise (`is_test_draft = 1`, `test_draft_source_id` → the original),
copying its `objective_ids_json`. Coverage filtered archived and user-scoped rows but not test
drafts, so both source and clone were bucketed under the same objective slug. The odd A, B, B, A
ordering came from `list_by_course_run`'s `ORDER BY module_id, slug, id` interleaving the clone
slugs.

Fix: exclude `is_test_draft` rows in `objective_coverage`. Test added in
`tests/test_course_repository.py::test_objective_coverage_ignores_test_draft_clones`.

Same fix applied to `module_review_service._load_context`, which filtered exercises the same way
and also omitted the test-draft check — AI module review was issuing a duplicate
`exercise_evidence` LLM call per test-run exercise. Test:
`tests/test_module_review_service.py::test_exercise_evidence_ignores_test_draft_clones`.

## ✅ Fix remaining chat scroll snapback: spacer collapse clamped scrollTop (2026-07-19)

The earlier `isAtBottom` fix (abs-distance pinned check) was necessary but not sufficient — the
snapback on the AI's first entry persisted. Second root cause in `MessageList.reserveTailSpace`:
it set `spacer.style.minHeight = '0px'` before re-measuring. In a real browser the forced layout
on the following `offsetTop` read shrinks `scrollHeight`, and the browser clamps `scrollTop` down
to the new maximum — dropping the anchored prompt so the content end lands at the viewport
bottom. The clamp also fires a scroll event with the reply end exactly at the fold (distance 0),
which re-marked the reader as pinned, so streaming kept carrying the view at the bottom. jsdom
does no layout, which is why no test caught it.

Fix: never collapse the spacer — its `offsetTop` (top edge) is the content-only end regardless of
its own height, so the runway is now computed and written in a single assignment. Since the turn's
growth exactly offsets the spacer's shrink, `scrollHeight` stays constant while anchored and no
clamp can occur. New regression test emulates browser clamping on every spacer resize (red on old
code → green). Full frontend suite: 99 files / 1346 tests green.


The snippet "test run" ran with no data files, so it would quietly fail for any exercise whose
snippet reads an uploaded file — despite predict-run supporting data files. Fixed by mounting them.

- **Backend.** `PredictRunSnippetDebugBody` gains optional `exercise_id`; when present,
  `debug_predict_run_snippet` loads the exercise (404 if missing) and routes through
  `build_run_kwargs(exercise, file_store)` — the same helper the real run + hidden-tests diagnostic
  use — so uploaded data files and resource overrides are mounted. The editor's per-snippet
  `before_script` still overrides any stored/exercise-level value.
- **Frontend.** `runSnippetDebug` sends `exercise_id: editingId` only when editing a saved exercise
  (omitted while creating, where no files exist yet).

TDD: added backend tests for data-file mounting, editor-`before_script`-wins, and unknown-id 404;
frontend test asserts create-mode omits `exercise_id`. Backend `test_exercise_routes.py` +
`test_predict_run_exercise.py` 95 green; frontend `ExerciseConfigView.test.tsx` 63 green.

## ✅ Per-snippet "test run" diagnostic for Predict & Run (2026-07-19)

Gave predict-run authors a way to confirm a snippet + its setup script behave as expected before
saving — the affordance pair/broken-code already had via "Run hidden tests".

- **Backend.** New manager-only ad-hoc endpoint `POST /exercises/debug/predict-run-snippet`
  (`exercise/routes.py`): runs a single snippet against its own `before_script` in the sandbox
  (mirroring `_handle_predict_run_run`'s setup→snippet path) with no saved exercise required, so it
  works on the editor's unsaved text. Returns `exit_code`/`stdout`/`stderr`/`language` plus a
  `setup_failed` flag (via `is_setup_failure`), with the internal `SETUP_FAILED_MARKER` stripped
  from surfaced output. Validates blank code (422) and language (400).
- **Frontend.** Per-snippet "Test run this snippet" button + raw-output `<dl>` under each snippet in
  the predict-run form (`ExerciseConfigView.tsx`), reusing the `.hidden-tests-debug`/`.debug-details`
  styles. Run state (`snippetRunningIdx`/`snippetResults`/`snippetErrors`) is keyed by snippet index;
  a failed setup script is called out distinctly from a failed snippet.

TDD: 7 backend endpoint tests (output/forwarding/setup-failure/validation/authz) + a frontend test
asserting the editor's snippet+setup are forwarded and output rendered (red → green). Backend
`test_exercise_routes.py` 82 green; frontend `ExerciseConfigView.test.tsx` 63 green.

## ✅ Per-snippet sandbox setup script for Predict & Run (2026-07-19)

Predict-run authors can now contrive the environment each snippet is interpreted against. Each
prediction item carries its own optional `before_script`, run with `sh` inside the sandbox
immediately before *that* snippet's code and independent of every other snippet (unlike the single
exercise-level `before_script` used by pair/broken-code).

- **Backend model.** Added `before_script: str | None` (max 32000) to `PredictionItem`
  (`exercise/routes.py`); `_prediction_items_to_storage` persists it only when non-empty and
  `_prediction_items_from_exercise` reads it back, so it round-trips through
  `prediction_items_json` and the manager list/read responses.
- **Execution.** `_handle_predict_run_run` (`chat_service.py`) now overrides the run kwargs'
  `before_script` with the current item's own value (popping it when the item has none), so each
  snippet runs against its own setup rather than any exercise-level default.
- **Coach context.** `_format_prediction_items` appends the setup script to the persona system
  prompt (never shown to the student) so reconciliation reflects the contrived environment.
- **Frontend.** New per-snippet "Sandbox setup script (optional)" `CodeField` (bash) in the
  predict-run form; `PredictionItemDraft`/`makePredictionItem`, the load-from-exercise,
  load-from-draft, and save-payload mappings all carry `before_script` (saved as `null` when blank).

TDD: added backend round-trip + per-item run-forwarding tests and a frontend save test (red →
green). Shared `FakeRunner` now records run kwargs. Affected suites green; 3 pre-existing
unrelated failures (CLI/LTI/indexing `FakeLLM.current_model`) untouched.

## ✅ Fix predict-run language ignoring the module/section copy-down default (2026-07-19)

New "Predict & Run" exercises always started as Python regardless of the parent module/section
language. Root cause: the copy-down effect in `ExerciseConfigView` only wrote
`pairForm.starter_code_language`, but predict_run stores language *per snippet*
(`predictionItems[].language`), seeded via `makePredictionItem()` (hardcoded `'python'`) in both the
initial state and `openCreate`. Only the "Add Snippet" button already used `resolvedDefaultLanguage`,
so the *first* snippet was always Python. (pair_coding / broken_code were unaffected — they read the
pairForm value the effect maintained.)

- Extended the copy-down `useEffect` to also map `resolvedDefaultLanguage` onto every prediction
  snippet while `editingId === null && !langOverridden` (identity-preserving when already matching).
- The per-snippet Language `<select>` now sets `langOverridden` on change, mirroring the pairForm
  select, so a manual snippet-language choice stops copy-down.

TDD: added a predict-run copy-down test in `ExerciseConfigView.test.tsx` (red → green). Full frontend
suite green (1343).
