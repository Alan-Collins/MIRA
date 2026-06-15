# Pair Coding

You and an AI partner solve a coding problem together. Each exercise puts you in one of two
roles.

## Driver vs. Navigator

- **Driver** — *you* write the code. The AI guides, asks questions, and suggests directions,
  but you type. The code editor is yours to edit.
- **Navigator** — *the AI* writes the code while you direct it: you decide the approach and
  review what it produces. The editor is read-only for you; you steer through the chat.

## The interface

- **Code panel** — editable when you're the driver, read-only when you're the navigator.
- **Run** *(driver only)* — runs your current code in a sandbox and shows the output in the
  terminal. **Run does not send anything to your AI partner.** It's just for you to check your
  code. Your code and its output are shared with your partner only when you **send a chat
  message**.
- **Terminal** — shows the output of your most recent run.
- **Code history (← →)** — step back and forward through snapshots of the code over time.
- **Chat** — discuss the problem, ask questions, and (as driver) deliver your code to your
  partner by sending a message.
- **About / Start Again / Ask Mentor / Leave Session** — same as in other exercises.

## Good to know

Your partner can quietly run **hidden tests** against your code to check whether it's correct,
and use the result to guide its hints — without showing you the tests themselves. So if it
nudges you toward an edge case, there's usually a reason.
