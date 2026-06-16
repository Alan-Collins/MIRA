# TA Office Hours

In TA Office Hours, you play the role of a teaching assistant holding offic hours.
An AI plays a student who has come to office hours confused about a concept. Your
job is to help them understand whatever they are confused about.

## Your role vs. the AI's

- **You explain; the AI learns.** Walk them through the topic step by step. Don't just state
  the answer. building concepts through a sequence of ideas is both an effective teaching
  approach and a good way to reinforce topics for yourself.
- **The AI's mistakes are on purpose.** It will misunderstand, make errors, and ask naive
  questions to give you something to teach. These are not counted against you — they're the
  exercise working as intended. MIRA's summarization pipeline excludes AI persona mistakes,
  but does pay attention to whether you correct those mistakes or not.

## The interface

- **Chat** — where the conversation happens. This is the main panel.
- **Code panel** — shows code relevant to the topic. In this exercise it's read-only. You can
  step back and forward through its history, but you don't edit or run it. Instead, Ask the
  AI to provide code examples. Start with a simple code example that illustrates the problem
  and then build on it to help explain the topic they asked about.
- **Terminal** — shows output from any code that was run as part of the scenario.
- **About** — re-opens the exercise description and instructions.
- **Start Again** — archives the current chat and begins a fresh session (your old session is
  saved).
- **Ask Mentor** — opens a side chat with your mentor if you get stuck (see
  [Mentor Chat](#mentor-chat)).
- **Leave Session** — exits; you'll be asked whether you're finished or still in progress.

## Getting the most out of it

Explain things step by step and in your own words. If the AI makes a mistake, explain why they
are wrong (don't just let it slide). That articulation is exactly what
[MIRA reads from the transcript](#how-mira-learns-about-you) to credit you with the topic. If
you leave mistakes unaddressed, that could give the impression you didn't know they were
mistakes.
