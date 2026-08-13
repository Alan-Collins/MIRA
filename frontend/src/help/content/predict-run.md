## Predicting before you run

The order is the whole exercise. There is **no Run button** until you have submitted a
prediction, and once you submit it the prediction box disappears — you can't edit it or take
it back after seeing the output.

That's deliberate, and it's in your interest. It is very easy to look at output and feel that
you knew it all along. Committing first is the only way to find out whether you actually did.

Two things make a prediction useful:

- **Be specific.** "It prints the list" is hard to score against reality. Predict the exact
  text, including the details you're unsure about — quotes, spacing, whether there's a
  trailing line. If you're torn between two answers, say which you'd bet on and why.
- **Say what you're reasoning from.** Name the part of the code doing the work ("the slice
  stops before index 3, so…"). If the output surprises you, that sentence is what tells you
  *where* your model of the code was wrong, rather than just *that* it was.

**Being wrong is not a problem here.** A confident wrong prediction is the most useful thing
you can produce in this exercise — it points at a specific gap that a correct prediction never
would. Don't hedge into vagueness to avoid being wrong; a vague prediction can't be wrong, and
it can't teach you anything either.

## Working through a snippet

You work one snippet at a time, and you can't skip ahead or go back. Each one goes through
three stages:

1. **Read and predict.** The snippet is shown read-only in the code panel, with the
   prediction form beside it. Write your prediction and submit it.
2. **Run.** The Run button appears. Click it, and the real output arrives in the terminal —
   and in the chat, so the AI sees exactly what you saw.
3. **Talk it through.** The Run button is replaced by **Next snippet**. The coach will pick up
   on the gap between your prediction and the output, or ask a follow-up if you got it right.

**The output doesn't end the snippet — pressing Next does.** Take as long as you want at stage
3. Ask questions, argue with the coach, try out an explanation and see if it holds. Nothing
moves on until you click Next, and once you do, that snippet is closed.

Some snippets read files or variables that were **set up for you before the code ran**. You
won't see that setup, and neither will the terminal — but the exercise description or the
coach will tell you when something was prepared. Work it into your prediction: "it reads
`data.txt`, and I don't know what's in it" is a perfectly good thing to notice, and it's often
exactly the point of the snippet.

Anything the code prints goes to the **terminal** panel. Use its clear button to tidy up
between snippets if the output is piling up.

## What the coach is doing

The AI you're talking to is a prediction coach, and it is working under one hard rule: **it
will not tell you what a snippet does before you've run it.** Not directly, and not by hinting.

Before the run it won't:

- confirm or deny your prediction — not even "close" or "hmm, are you sure?";
- offer you a list of possible answers to choose between;
- write an example prediction for you;
- rule anything out ("it won't error" is as much of a giveaway as telling you outright).

If your prediction is a joke, a question, or "no idea", it will ask you for a real one. That's
not pedantry — the exercise doesn't work without a genuine commitment, and the form will let
almost anything through, so the coach is the only thing checking.

**After** the run, everything changes and it will happily dig in. Expect it to ask what you
expected and why *before* it explains anything. Answer that honestly, even when you're not sure
— working out where your reasoning diverged is worth more than being handed the mechanism, and
the coach will supply the mechanism anyway if you get stuck.

If you want a longer discussion than the snippet warrants, **Ask mentor** opens a side chat
(see [Mentor Chat](#mentor-chat)).

## Finishing a session

The exercise is complete when **every snippet has been predicted and run**. There's no Next
button on the last snippet, so nothing pushes you on — finish the discussion properly and then
leave the session.

If you stop partway through, that's fine: the snippets you finished are recorded, and you can
come back. Use **Start Again** only if you want a clean run at the whole thing; it archives the
current conversation and starts a fresh one.

What gets recorded is worth knowing, because it's not what people expect:

- **Your predictions count because they came first.** A correct prediction made before the
  reveal is the strongest evidence there is that you can read code and trace it. The same
  statement made after seeing the output isn't — MIRA can tell the difference, and it checks.
- **Your explanations after the run count too**, when they're yours. Saying *why* the code
  produced that output — the mechanism, not a restatement of what appeared — is what gets
  credited, so it's worth putting into words rather than just nodding along.
- **Wrong predictions are recorded as what they are**: a specific idea about the code that
  turned out not to hold. That's how MIRA finds the gaps worth practising, and it's how the
  mentor knows what to work on with you.

See [How MIRA learns about you](#how-mira-learns-about-you) for the fuller picture.
