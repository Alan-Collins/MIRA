## How this exercise works

The student held a written brief for a small command-line tool and instructed an
AI persona to build it. **The persona never saw the brief, and the student never
saw the code** — the tool was compiled to bytecode in the sandbox and its source
deleted, so it was runnable but unreadable. Their job was to find out whether it
actually did what the brief said, by running it.

The assessed skill is the loop: form a hypothesis about the behaviour, design an
experiment that would discriminate between it and the alternatives, express that
experiment as bash, run it, refine. The **probe scripts are the evidence**, not
the chat — score their writing against those, and read the sequence as
refinement rather than judging runs one at a time.

The decision points below are what the brief deliberately left open; the persona
resolved each in the cheapest way the student's words allowed, so each is in
effect a planted bug. A tool behaving wrongly is the exercise working — it is
evidence about the student's *specification*, never a mistake in their code.

"I thought it counted blank lines" is a fact about this tool and is not a
misconception. "I thought `wc -l` counts characters" is.
