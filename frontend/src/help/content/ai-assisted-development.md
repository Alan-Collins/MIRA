# AI-Assisted Development

You are given a description of a command-line tool. The AI is **not**. Your job is to
instruct it until the tool does what the description says, and then work out whether it
actually does — without ever seeing the code it wrote.

This is practice for working with AI on real projects, where the AI writes more code than
you could read, or code you couldn't have written yourself. The skills are describing
software precisely and checking that code you can't read behaves correctly.

## What you can and can't see

You can see:

- The **exercise description** — what the tool is supposed to do. Only you have this.
- The **invocation contract** — the exact command name and its arguments. This is fixed;
  neither you nor the AI can change it.
- The **tool panel** — the output of running the tool's `--help`. Click the header to
  expand or collapse it.

You cannot see the code. Nothing you do in this exercise will show it to you.

The help text is produced by actually running `--help` on the tool that exists right now,
so it is always accurate. But it only documents the arguments. It won't tell you what
happens with an empty file, a blank line, or anything else unusual — that's for you to
find out.

## The AI takes you at your word

The AI has no description to work from, only your instructions. Where your instructions
don't settle a question, it picks an answer — and it picks the cheapest one your words
allow. It isn't trying to trick you. Everything it does is something your instructions
permitted; if you re-read what you wrote, you'll be able to see how it got there.

So a working tool usually means you specified it well, and a broken one usually means
there was a gap. Being precise up front is faster than correcting afterwards.

You can ask it direct questions — "what does it do if the file is empty?" — and it will
answer honestly. It won't volunteer anything, so you have to think of the question first.

## Nothing is shared unless you send it

**This exercise is different from Pair Coding and Broken Code.** There, your code and
terminal output are attached to your messages automatically. Here they are not.

The AI sees only what you type in the chat. It does not see your script, and it does not
see your output. If you want it to know that something went wrong, describe it — or copy
the output into a message yourself.

This is deliberate. Working out what to tell the AI is part of the exercise.

## Testing the tool

- **Script panel** — write a Bash script here to try the tool out. Create input files
  with a heredoc, run the tool, look at what comes back.
- **Run** — runs your script. Unlimited, and never seen by the AI.
- **Terminal** — the output of your last run.
- **Files** — what's in the working directory.

A starting point that makes an input file and runs the tool:

```bash
cat > reads.fa <<'EOF'
>seq1
ACGT
EOF

seqstat reads.fa
```

Change the input, run it again, and see whether the answer is what the description says it
should be. Work out the right answer yourself first — otherwise you'll accept whatever the
tool prints.

## Submitting

**Submit for checking** runs the instructor's checks against the tool. You get a limited
number of submissions, shown next to the button, so test the tool yourself before spending
one. (Some exercises allow unlimited submissions.)

A failed submission tells you **how many** checks failed, not which ones. If you're stuck,
**Reveal a failing check** shows you one of them. Revealing is unlimited and doesn't cost a
submission — it's there so you're never stuck, though the exercise is more useful if you
find the problems yourself.

When every check passes the exercise is complete, and you'll see two things worth reading:

- **What your testing missed** — the checks that were still failing the *first* time you
  submitted. Those are the cases your own probing hadn't caught yet.
- **What your brief left open** — the decisions your instructions didn't settle, and what
  the AI chose for each. The ones marked "AI decided" are the gaps in your description.

## Good to know

- Fixing a problem means going back to the chat and giving the AI a better instruction.
  You never edit its code.
- When the AI changes the tool, a note appears in the chat. Re-open the tool panel — the
  interface may have changed.
- If the tool fails to start, you'll be told. That's a fault in the tool, not in your
  script.
