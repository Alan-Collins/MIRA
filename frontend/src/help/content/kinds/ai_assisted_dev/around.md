**Top bar**

- **About** - The description of the tool the AI needs to build. Only you have this. It opens by itself the first time you enter the exercise; this button brings it back.
- **Run** - Runs the script in the code panel. Unlimited.
- **Start Again** — archive this conversation and begin a fresh one.
- **Leave Session** - Step away or finish. You'll be asked which: "I'm finished" hands the transcript to the summarizer, "Still in progress" leaves the session to come back to.
- **?** - Show this help message again.

**On the left - your workspace. The AI sees none of it.**

- **Code** — a bash script where you test the AI's tool. The tool is on the PATH, so you call it by the name in the invocation contract.
- **Output** - A read-only terminal showing the output of your last run.
- **Files** - The files and directories in your working directory, if the exercise provides any.
- **Ask mentor** — a second AI you can step aside and consult.

**On the right - the AI and its tool**

- **The tool** - The output of running `--help` on the tool as it exists right now, plus the invocation contract in the header. Click the header to open and close it. This is all you ever see of what the AI wrote.
- **Chat** — where you and the AI talk. Everything the AI knows about the tool, you typed here.
- **Submit for checking** - Runs your instructor's tests against the tool. You're told how many failed and how many design choices you still haven't pinned down, but not which ones. The submissions you have left are shown next to the button.
- **Reveal a failing check** - Shows you one of the checks that failed. Unlimited, and doesn't spend a submission.
- **Get a hint about an open decision** - Points you at a design choice your instructions haven't settled.
