# Pair Coding

You and an AI partner solve a coding problem together. Each exercise puts you in one of two
roles.

## Driver vs. Navigator

- **Driver** — *you* write the code. The AI guides, asks questions, and suggests directions,
  but you type. The code editor is yours to edit.
- **Navigator** — *the AI* writes the code while you direct it: you decide the approach and
  review what it produces. The editor is read-only for you; you steer through the chat. The
  AI may occassionally make deliberate mistakes so don't relax just because you aren't
  the one writing code.

## The interface

- **Code panel** — editable when you're the driver, read-only when you're the navigator.
  View as either "source" (the raw code) or "diff" (the changes since last snapshot). The code
  panel is a functional IDE and supports things like auto indent and autocompletion of
  variables using enter.
- **Run** *(driver only)* — runs your current code and shows the output in the terminal.
  **N.B.,** Run does not send anything to your AI partner. It's just for you to check your
  code. Your code and its output are shared with your partner only when you send a chat
  message.
- **Terminal** — shows the output of your most recent run (if any).
- **Code history (← →)** — Use the left and right arrow to navigate backward and forward 
  through the history of code changes (code is snapshotted when a message is sent by whoever
  is coding).
- **Chat** — discuss the problem, ask questions, and (as driver) send messages to ask your
  partner what they think of your changes (message is required to send those changes).
- **About** — re-opens the exercise description and instructions.
- **Start Again** — archives the current chat and begins a fresh session (your old session is
  saved).
- **Ask Mentor** — opens a side chat with your mentor if you get stuck (see
  [Mentor Chat](#mentor-chat)).
- **Leave Session** — exits; you'll be asked whether you're finished or still in progress.

## Good to know

Your partner can run hidden tests defined by the exercise creator against your code to check
whether it's correct, and use the result to guide its hints. The tests and their outputs will
not be shared with you - they are meant to help the AI judge when the exercise is completed.
If the AI suddenly starts nudging you toward an edge case, it might indicate that you've missed
something a test revealed.
