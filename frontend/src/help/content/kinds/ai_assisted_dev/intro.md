You are given a description of a command-line tool. The AI is not given that description. Your job is to write the specification of what the AI needs to build and then to check that the AI code does what you'd expect.

Here's the shape of it:

1. Tell the AI what to build. The chat is the only channel you have — it can't see your script, your terminal output, or the exercise description.
2. The AI writes the tool. You never see the code. All you get is the output of its `--help`, in the **The tool** panel above the chat.
3. Test it yourself. The code panel is a **bash** script: make an input file, run the tool on it, and look at what comes back.
4. When something is wrong, work out what the AI has done and tell it what to change.

The AI has been given a list of design choices that impact how the software will work. For each choice, the AI has been instructed to follow your instructions if you provide any, but otherwise to take the easiest possible approach. If you find that the software does not behave as intended, figure out what the AI might be doing wrong and instruct it how to correct the mistakes.

Once you think the software is working correctly, you can verify against tests authored by your course instructor. You'll get a count of how many design choices remain unaddressed and how many tests the AI code failed. If you are struggling to figure out what you have missed you can get a hint through the check interface.

Once you have covered all the design choices and the code passes all tests, the exercise is complete.
