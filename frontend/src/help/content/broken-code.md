# Broken Code

You're given some code with something wrong with it. It might be that the code won't run
or it might just be that there is something in the code which is bad practice. This exercise
provides an opportunity to practice your debugging skills. It also forces you to think through
the problem before you try to fix it.

## The diagnosis gate

The editor starts **locked** — you can't edit or run the code yet. First you fill in a short
diagnosis:

1. **What is this code intended to do?**
2. **What is wrong with it?**
3. **How would you fix it?**

A debugging coach reviews your diagnosis. When it judges that you genuinely understand the
problem, it **unlocks the editor**.

You are able to send messages before the editor unlocks. However, the debugging coach wants you
to think through the three diagnosis components yourself so it won't be very helpful. Try to
rely on the diagnosis form to guide you to an understanding of the code that fits all three
questions.

## After unlocking

- The **code editor** becomes editable.
- The **Run** button appears so you can run the code and check your fix (Add `print`/`echo` 
statements to confirm the behavior you expect).
- The **terminal** shows your output.

**N.B.,** The debugging coach AI can only see your code changes when you send a message.
The result of clicking "Run" is only visible to you.

## Your role vs. the coach's

You do the diagnosing and the fixing. The coach guides you with questions and hints but
**won't hand you the answer**. It can also run hidden tests behind the scenes to see whether
your fix actually works, using that to steer its next hint.
