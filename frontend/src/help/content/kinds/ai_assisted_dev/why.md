AI is increasingly being used to develop software, including using AI to author code. However, AI cannot be relied upon to develop software by itself. Humans are still needed to write the specifications of what the AI needs to build **and** identify issues when the AI inevitably writes something that doesn't work.

Modern AI's can *mostly* follow instructions when given comprehensive specifications of what they need to write. However, if the specification is ambiguous, the AI is prone to use lazy solutions or hallucinate requirements that can cause issues. 

For small or simple software, a human can read AI-authored code to identify issues. However, when AI is used to develop complex code or make edits to large codebases, it might be ineffective or impractical for a human to manually review code changes. Instead, testing the functionality of the software may be the most effective approach.

Important skills for effective use of AI in software development therefore include
1. The ability to design software and write precise specifications for how it should work; and
2. The ability to check whether the AI's solution actually meets the requirements

This exercise provides an opportunity to practice those skills. There are several features of this exercise that are intended to mimic real AI-assisted development:
- The AI relies completely on your description of how the software should work.
- The AI doesn't self-correct its mistakes. You need to figure out what the AI has done wrong.
- The AI has been instructed to make lazy choices, ensuring that each exercise has actionable issues.
- You are not able to see the AI code - it's hidden in the interface and compiled into an unreadable binary in the run environment. That means you need to design tests to assess whether the software is working correctly.


