# How to use claude code

## Carrying out a project or sub-project

### Planning

This basic approach seems to work for getting ready to implement large changes:

1. Before prompting claude to do anything, write a narrative description of what you want. 
2. Identify any files or code components that relate to what you are planning.
3. Ask Claude to review your narrative and identify any gaps or other things you should consider.
4. Once you are happy with your narrative, ask Claude to prepare a multi-step plan.
5. Ask Claude to write a prompt for each step that explains to a new session of claude code how to perform that step entirely. Each prompt should instruct Claude to do the following key things that seem to help:

  * **Before doing anything else**, read all three files above. Then create `TASKS.md` in the project root listing every task you need to complete, including details of approach, key files, and tests you need to write. Use checkboxes (`- [ ]`). You must not consider yourself done until every checkbox is checked off.
  * **After adding any new feature or changing an existing feature**, track the changes you have made in a file called `CHANGES.md`. Briefly describe the intention of the change and refer to the files that were changed. Highlight any important code changes that were made during the change.
  * **Once you have finished making code changes**, write a script for user acceptance testing. Refer to the files included in this prompt as well as the `TASKS.md`and `CHANGES.md` files that you wrote. The UAT script should be written so that a new Claude code session is able to follow the script and understand which steps to take for each point. It should be very clearly stated what steps should be followed and what result should be observed. Define the criteria for a PASS or FAIL condition explicitely. Ensure that every change you have made is covered by the UAT script.

6. In a new session, provide the narrative, the plan, and the prompts, and ask the new claude if the plan and prompts will be effective for implementing the desired changes. Ask for feedback or suggestions for improvements to the prompt, but state that the agent should not perform the steps described in the prompt - this is just for reviewing and improving the prompt.

### Implementing

1. Give a new session of Claude the prompt developed above
2. Supervise the implementation of any changes
3. If Claude stops in the middle of the tasks, prompt to resume with "Read TASKS.md and continue from where you left off."
4. Once it's done, confirm that CHANGES.md is completely written.
5. Start a new session and ask Claude to review the `TASKS.md` and `CHANGES.md` files and all associated code changes and determine whether all of the tasks were effectively completed given the record in the `CHANGES.md` file. Also ask Claude to identify whether any bugs are likely to occur given the changes that were made.
6. If Claude identifies any bugs or missed tasks, ask that it fixes the bugs and makes the changes and updates the `CHANGES.md` file accordingly. Then ask that it updates the UAT script to reflext the changes.

### UAT
