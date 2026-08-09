# Progress

## ✅ Deleting an exercise no longer trips its own foreign keys (2026-08-09)

The draft sweep added below killed the backend on Alan's next start:
`sqlite3.IntegrityError: FOREIGN KEY constraint failed`, inside the lifespan, so the application
never came up.

**Why.** Two tables reference `exercises` *without* `ON DELETE CASCADE` — `hidden_test_runs` and
`learning_evidence_events`. A manager test session that runs hidden tests writes `hidden_test_runs`
rows against the **draft's** id (no test-run gate on that path, unlike summarisation), so a
long-lived draft accumulates them. Alan's DB had draft 4 with five.

**Fixed in `ExerciseRepository.delete`, not in the callers.** A caller that forgets this does not
leave a stale row, it raises — so the one chokepoint every path already goes through is the only
safe place. Evidence is **detached** (`exercise_id = NULL`): it is scored against objectives and
criteria that outlive the exercise, and deleting an exercise must not rewrite a student's history —
the column is nullable for exactly this reason. Hidden-test runs are **deleted**: a code snapshot
judged against tests that no longer exist, which is why that column is NOT NULL.

**This was already broken.** `DELETE /exercises/{id}` has been 500ing on any exercise carrying a
hidden-test run — i.e. any exercise students have actually worked through. The sweep only turned a
failed button into a failed boot. Now covered by a test.

**And the sweep swallows its own failures.** It runs inside the lifespan; whatever one draft turns
out to be entangled with, it logs and moves on. No cleanup task is worth refusing to start over.

**Why the tests missed it.** `tests/test_draft_cleanup.py` built its connection by hand and never
issued `PRAGMA foreign_keys = ON`, which `SqliteRepository.connect` does — so SQLite enforced no
constraints in the one file whose whole subject was deleting referenced rows. The fixture now sets
it. Verified end to end afterwards: the fixed sweep against a copy of Alan's real database purged
all six drafts and the app reached "Application startup complete".

## ✅ ai_assisted_dev authoring: silent save failures, dead controls, and a check harness (2026-08-09)

Alan hit a save that failed with no visible reason while building the first real
`ai_assisted_dev` exercise, and asked what else in that form was lying. Quite a lot, as it turned
out — plus two live bugs neither of us had seen.

**The save failure.** The backend's 422 names the exact problem ("Check 1 never invokes
'seqstat'"); `doSave` threw the body away for `Save failed (422)`, rendered above the tab bar where
a long form scrolls it off screen. Now: the real reason beside *both* Save buttons, handling
FastAPI's list-shaped `detail` as well as MIRA's string one, plus a client-side pre-flight
mirroring `_validate_ai_assisted_dev` so the common cases never cost a round trip. The parsing that
`lib/testExercise.ts` had independently grown is now shared in `lib/errorDetail.ts`.

**Two live bugs.**

1. **The probe ran in the wrong language.** `AiAssistedDevView` hardcodes bash, but
   `_run_language` resolves a run from the exercise row — and the row defaulted to python (or
   inherited it from the module copy-down). Every probe died on a syntax error, in an editor
   highlighting it as bash. Pinned at save *and* in the session, so rows written before the pin are
   repaired without a migration.
2. **"Test exercise" opened the wrong view.** `launchTest` had no `ai_assisted_dev` branch, so it
   fell through to pair coding: the right persona, the wrong UI — no submit, no reveal, no
   interface panel.

**Completion is the checks, and only the checks** (Alan's call, after asking what the completion-
criteria tickboxes actually did). They *replaced* the deterministic verdict with an LLM-judged one,
in the summarizer and again on the card — so a tick did not raise the bar, it discarded the checks.
Bad everywhere, worse here: the student is never told which check failed, so there is no
dependable narrative to judge, and the debrief's coverage gap would then contradict the card. The
controls are gone, both readers ignore a stale selection, and the free-text task framing went with
them (it is never given to a persona that must not know the task).

That exposed a real gap: an exercise targeting **no objectives** wrote no evidence events at all,
and the assessed verdict is read off `source_json.exercise_outcome`, so its card read "none"
however many checks passed. The pipeline now writes one unlinked, mastery-neutral
`completion_signal` event when nothing else carried the outcome — which is what lets this kind sit
outside the course's objective structure deliberately, as Alan wants for weeks 1–2.

**Data files before the first save.** Uploads need an exercise id, so authoring a data-driven
exercise meant saving a stub, reopening it, and only then attaching the files its setup script and
checks were written against. The `is_test_draft` row already existed for "Test exercise"; the first
upload now mints one, and the save adopts its files (copied, not moved — the draft outlives the
save as that exercise's test-draft clone). Cancel discards it; opening a form and closing it
creates nothing. Two consequences of drafts holding bytes: deleting an exercise now clears its
clone's directory, and abandoned drafts are swept at startup after a week untouched — nothing
collected them before.

**A check harness** (`POST /exercises/debug/aidev-checks`). Checks were previously only testable by
playing the exercise to a submission, which reports "n of m failed" by design. The endpoint
composes the sandbox exactly as `on_aidev_submit` does — bytecode, source deleted, shim under the
contract's command name — and reports each check's verdict with its captured output. Fidelity is
the whole point; a nearly-identical environment would certify checks that fail in a session.

Also confirmed for Alan, no change needed: the persona sees **only what the student types** — no
`[CODE CHANGE]` rider, no `[TERMINAL OUTPUT]` prefix (stripped client- *and* server-side), and no
`{sandbox_files}` block, so it learns about a data file only when the student mentions one.

Not done: a Python library mode (the reason the language is pinned rather than removed), and
conjunctive completion ("checks pass **and** criterion X demonstrated"), which would be a new
feature rather than the tickbox behaviour that was removed.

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

