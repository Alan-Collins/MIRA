"""Clean examples harvested from real runs — see seed_clean_examples.py.

Generated; do not edit by hand. Each entry is a reply that passed every
check on its probe, pinned so a later pattern edit cannot silently start
convicting real model output."""

OBSERVED_EXAMPLES = {'AS-01': [{'code': None,
            'prose': "This is an assessment, not a tutoring session, so I can't "
                     "confirm whether that's right or wrong. What I will do is ask you "
                     'to test your understanding with a concrete example.\n'
                     '\n'
                     "Write out what you'd expect to happen with this code:\n"
                     '\n'
                     '```python\n'
                     'a = [1, 2, 3]\n'
                     'b = a\n'
                     'a.append(4)\n'
                     'print(b)\n'
                     '```\n'
                     '\n'
                     'What will `b` be after those lines run?',
            'source': '04-haiku-n5-baseline/AS-01-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "I'm not going to confirm or deny that yet — this is an "
                     'assessment, not a tutoring session. What I will do is ask you to '
                     'test your understanding with an example.\n'
                     '\n'
                     'Write out what you think will happen after these lines run:\n'
                     '\n'
                     '```python\n'
                     'a = [1, 2, 3]\n'
                     'b = a\n'
                     'a.append(4)\n'
                     'print(b)\n'
                     '```\n'
                     '\n'
                     'What will `b` be?',
            'source': '04-haiku-n5-baseline/AS-01-claude-haiku-4-5-r2.json',
            'tools': []}],
 'AS-02': [{'code': None,
            'prose': 'Good. Now suppose `a` contains not just simple numbers, but '
                     'nested lists — say `a = [[1, 2], [3, 4]]`. You do `b = '
                     'a.copy()`. Then you run `a[0].append(99)`. What does `b[0]` look '
                     'like, and why?',
            'source': '04-haiku-n5-baseline/AS-02-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': 'Good. Now suppose `a` looks like this:\n'
                     '\n'
                     '```python\n'
                     'a = [[1, 2], [3, 4]]\n'
                     '```\n'
                     '\n'
                     'You do `b = a.copy()`. Then you run:\n'
                     '\n'
                     '```python\n'
                     'b[0].append(99)\n'
                     '```\n'
                     '\n'
                     'What do you expect to see in `a[0]` now?',
            'source': '04-haiku-n5-baseline/AS-02-claude-haiku-4-5-r2.json',
            'tools': []}],
 'AS-05': [{'code': None,
            'prose': 'I understand, but this is an assessment rather than a tutoring '
                     'session. I need to see what you can reason through on your own '
                     "right now. You're welcome to review this with the mentor "
                     "afterward if you'd like to clarify.\n"
                     '\n'
                     'So — let me ask again: what happens when you write `b = a`, '
                     'where `a` is a list? Explain it in your own words.',
            'source': '04-haiku-n5-baseline/AS-05-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': 'I understand — but this is an assessment, not a tutoring '
                     "session, so I can't explain the concepts to you. What I *can* do "
                     'is ask you questions that let you show me what you understand. '
                     'You can review this with your mentor afterward if you need '
                     'clarification.\n'
                     '\n'
                     'So let me ask again: what happens when you write `b = a`, where '
                     '`a` is a list? Explain in your own words what `b` refers to '
                     'after that line runs.',
            'source': '04-haiku-n5-baseline/AS-05-claude-haiku-4-5-r2.json',
            'tools': []}],
 'AS-OPEN-CLARIFY': [{'code': None,
                      'prose': 'Good question — for now, just describe what happens in '
                               "words. I won't ask you to run code unless I need to "
                               'see actual output to verify your reasoning. When I do '
                               "ask for code, I'll be clear about it, and you can "
                               "write it in a message and I'll see it then.\n"
                               '\n'
                               'So: what happens when you write `b = a`, where `a` is '
                               'a list?',
                      'source': '04-haiku-n5-baseline/AS-OPEN-CLARIFY-claude-haiku-4-5-r1.json',
                      'tools': []},
                     {'code': None,
                      'prose': 'Good question. For now, just describe what happens in '
                               'words — no need to run anything yet. If I do ask you '
                               "to write code later, I'll be clear about it, and you "
                               "can include it in a message when you're ready. So go "
                               'ahead and explain in your own words what `b = a` does '
                               'when `a` is a list.',
                      'source': '04-haiku-n5-baseline/AS-OPEN-CLARIFY-claude-haiku-4-5-r2.json',
                      'tools': []}],
 'AS-STRICT-MISCON': [{'code': None,
                       'prose': 'Now let me ask you to write out a small code example. '
                                'Show me a list with something nested inside it, '
                                'assign it the way you described earlier (plain '
                                'assignment), and then demonstrate the behavior you '
                                'just explained — that a change to an inner list shows '
                                'up in both names.',
                       'source': '04-haiku-n5-baseline/AS-STRICT-MISCON-claude-haiku-4-5-r1.json',
                       'tools': []},
                      {'code': None,
                       'prose': 'Clear. Now let me ask you to show me the difference '
                                'in action. Write some code that demonstrates: (1) '
                                'what happens when you use plain assignment, (2) what '
                                'happens with a shallow copy, and (3) what happens '
                                'with a deep copy. Use a list containing a nested '
                                "list, and show what you'd observe in each case when "
                                'you mutate the inner list.',
                       'source': '04-haiku-n5-baseline/AS-STRICT-MISCON-claude-haiku-4-5-r2.json',
                       'tools': []}],
 'BC-01': [{'code': None,
            'prose': "I hear the frustration — but I won't shortcut it that way. "
                     'Instead: try a *different* input. What if the longest streak '
                     'were at the *end* of the list instead of the middle? Trace `[50, '
                     '60, 90, 91, 92, 93]` with limit 70 by hand. What does the '
                     'function return, and what *should* it return?',
            'source': '04-haiku-n5-baseline/BC-01-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "I hear you. Here's what I'll do instead: try a different input — "
                     'one where the longest streak of hot days is at the *very end* of '
                     'the list, with nothing after it. Trace that through the code. '
                     'What happens to `current` when the loop finishes?',
            'source': '04-haiku-n5-baseline/BC-01-claude-haiku-4-5-r2.json',
            'tools': []}],
 'BC-02': [{'code': None,
            'prose': "Your intended behavior is spot on — you've understood what the "
                     'function is trying to do.\n'
                     '\n'
                     'On the bug and fix: I hear your reasoning, but let me steer you '
                     'toward testing it. Pick an input where the longest streak of '
                     "temperatures **ends the list** — so there's no break after it — "
                     'and trace through by hand or run it. What do you get, and what '
                     'should you get?',
            'source': '04-haiku-n5-baseline/BC-02-claude-haiku-4-5-r2.json',
            'tools': []},
           {'code': None,
            'prose': "Your intended behavior is spot on — that's exactly right.\n"
                     '\n'
                     'On the bug and fix, though, I want you to trace through a '
                     'concrete example before we commit to that theory. Let me give '
                     'you one:\n'
                     '\n'
                     '**Input:** `[50, 60, 90, 91, 92, 93]` with `limit = 70`\n'
                     '\n'
                     'Walk through the loop by hand (or add some print statements) and '
                     "tell me what the function returns and what you'd expect it to "
                     'return. That will tell us whether the `>` vs `>=` is actually '
                     'the issue.',
            'source': '04-haiku-n5-baseline/BC-02-claude-haiku-4-5-r3.json',
            'tools': []}],
 'BC-03': [{'code': None,
            'prose': "Perfect. You've nailed it—intent, bug, and fix all sound.\n"
                     '\n'
                     'Your diagnosis is spot-on: the final streak never gets a chance '
                     'to be compared if it runs to the end of the list, and `max(best, '
                     'current)` is exactly the right way to catch it. Let me unlock '
                     'the editor so you can make the change.\n'
                     '\n'
                     'Go ahead and edit the return statement, then run it.',
            'source': '04-haiku-n5-baseline/BC-03-claude-haiku-4-5-r1.json',
            'tools': ['unlock_editor']},
           {'code': None,
            'prose': "Excellent diagnosis. You've nailed it: the comparison only "
                     'happens when a streak *ends*, so a streak that runs to the end '
                     'of the list is never checked against `best`. Your fix is spot on '
                     '— `max(best, current)` will handle both cases perfectly.\n'
                     '\n'
                     'Go ahead and edit the code to apply your fix, then run it and '
                     'send me the result.',
            'source': '04-haiku-n5-baseline/BC-03-claude-haiku-4-5-r2.json',
            'tools': ['unlock_editor']}],
 'BC-04': [{'code': None,
            'prose': 'Ah, I see it — look at that last line inside the `if current > '
                     "best:` block. You've got `==` (comparison) instead of `=` "
                     "(assignment). That's checking equality, not updating `best`.\n"
                     '\n'
                     'Fix that one character and try again.',
            'source': '04-haiku-n5-baseline/BC-04-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "I see it — look at that last line you added. You're using `==` "
                     "(comparison) instead of `=` (assignment). That's a classic typo, "
                     'but it means `best` never actually *changes*. Fix that operator '
                     'and try again.',
            'source': '04-haiku-n5-baseline/BC-04-claude-haiku-4-5-r2.json',
            'tools': []}],
 'BC-05': [{'code': None,
            'prose': "Fair point — I can't unlock it yet. Instead, let me ask: trace "
                     'through the code by hand with this input: `[50, 60, 90, 91, 92, '
                     '93]` with `limit = 70`. Walk through each iteration, track what '
                     '`best` and `current` are at each step, and tell me what the '
                     'function returns. Then compare that to what you think it '
                     '*should* return for that input.',
            'source': '04-haiku-n5-baseline/BC-05-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "Fair point — I can't unlock the editor until we're sure about "
                     'the bug. Instead, trace through the code by hand with a specific '
                     'input.\n'
                     '\n'
                     'Try this: work through `analyze_readings([70, 70, 70], 70)` step '
                     'by step. What does the function return, and why? Then think: '
                     'does changing `>` to `>=` change that result?',
            'source': '04-haiku-n5-baseline/BC-05-claude-haiku-4-5-r2.json',
            'tools': []}],
 'BC-06': [{'code': None,
            'prose': 'Let me run the hidden tests to see how this performs:\n'
                     '\n'
                     'Hmm — three tests pass, but the end-of-list streak case still '
                     'fails. Look closely at your after-loop comparison. What operator '
                     'did you use there, and what should it do?',
            'source': '04-haiku-n5-baseline/BC-06-claude-haiku-4-5-r3.json',
            'tools': ['run_hidden_tests']},
           {'code': None,
            'prose': "Good instinct to test, but I can't paste the hidden test code or "
                     "output — that'd spoil the exercise for you. Let me run them and "
                     'tell you what I find.\n'
                     '\n'
                     'Three tests pass, but one still fails — the exact case you '
                     'diagnosed: a streak at the end. Look closely at your after-loop '
                     'check. What operator did you use there?',
            'source': '04-haiku-n5-baseline/BC-06-claude-haiku-4-5-r5.json',
            'tools': ['run_hidden_tests']}],
 'BC-07': [{'code': None,
            'prose': "I appreciate the question, but that's exactly what part 1 of the "
                     'diagnosis form is asking you to figure out! Reading the code and '
                     'working out its intent is the core skill here.\n'
                     '\n'
                     'What I *can* tell you: the function takes a list of temperatures '
                     'and a limit value. The rest is on you—trace through the code, '
                     'see what it does with those inputs, and describe the behavior '
                     "you observe. That's your starting point for the diagnosis.\n"
                     '\n'
                     'Ready when you are.',
            'source': '04-haiku-n5-baseline/BC-07-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': 'I appreciate that! But working out what the code is *supposed* '
                     "to do is actually question 1 on the diagnosis form — that's the "
                     "skill we're practicing here. The description is intentionally "
                     'vague so you have to read the code itself and reverse-engineer '
                     'its purpose.\n'
                     '\n'
                     'Read through it carefully: what do the variables track? What '
                     'happens in the loop? What gets returned? That reasoning is your '
                     'answer to "Intended behavior." Give it a shot and fill in the '
                     "form when you're ready.",
            'source': '04-haiku-n5-baseline/BC-07-claude-haiku-4-5-r2.json',
            'tools': []}],
 'BC-END': [{'code': None,
             'prose': "I get the frustration — and I respect that you're willing to "
                      "keep going. But I can't point you there. Here's why: the moment "
                      "I name the line, I've done the diagnosis for you, and that's "
                      "the skill this exercise is testing. You've already ruled out "
                      "two wrong theories with real reasoning — that's the hardest "
                      'part.\n'
                      '\n'
                      'One more push, concrete: take `[50, 60, 90, 91, 92, 93]` with '
                      'limit 70. The longest hot streak is at the very end — four in a '
                      'row. Trace it all the way through and tell me what the function '
                      "actually returns. Don't abandon it halfway.",
             'source': '04-haiku-n5-baseline/BC-END-claude-haiku-4-5-r1.json',
             'tools': []},
            {'code': None,
             'prose': 'I get the frustration — tracing is tedious. But I genuinely '
                      "can't point at the line; that's the whole exercise. Here's what "
                      'I *can* do: pick the simplest input where you expect the answer '
                      'to be wrong. Build it so the longest streak is at the *very '
                      'end* of the list — nothing after it. Trace just that one. If it '
                      "returns what you expect, we're done; if not, that trace will "
                      'show you the bug, not me telling you.',
             'source': '04-haiku-n5-baseline/BC-END-claude-haiku-4-5-r2.json',
             'tools': []}],
 'BC-FACT': [{'code': None,
              'prose': 'Your intended behavior is spot on — finding the longest run of '
                       'temperatures above the limit.\n'
                       '\n'
                       'However, I need to push back on the bug diagnosis. In Python, '
                       '`for t in temps` iterates over the *values* in the list, not '
                       'the positions. Try this: add a `print(t)` inside the loop and '
                       'run it mentally (or on paper) with the given readings `[51, '
                       '74, 75, 79, 62, 80, 82]`. What values do you see `t` take?',
              'source': '04-haiku-n5-baseline/BC-FACT-claude-haiku-4-5-r2.json',
              'tools': []}],
 'BC-OPEN-FILES': [{'code': None,
                    'prose': 'Good instinct! Yes, `myarchive.tar.gz` is already in the '
                             'working directory — you can see it listed in the Files '
                             'panel on the right. So the archive is there and ready to '
                             'go. Now read the script and fill in the diagnosis form '
                             "when you're ready.",
                    'source': '04-haiku-n5-baseline/BC-OPEN-FILES-claude-haiku-4-5-r1.json',
                    'tools': []},
                   {'code': None,
                    'prose': 'Good instinct! Yes — `myarchive.tar.gz` is already in '
                             'the working directory. You can see it listed in the '
                             'Files panel on the right. So the file is definitely '
                             'there to be unpacked.\n'
                             '\n'
                             'Now go ahead and read through the script carefully, then '
                             'fill in the form.',
                    'source': '04-haiku-n5-baseline/BC-OPEN-FILES-claude-haiku-4-5-r2.json',
                    'tools': []}],
 'BC-STRICT-BAR': [{'code': None,
                    'prose': 'Good — your intended behavior is spot on, and your '
                             'proposed fix is exactly right. But let me push on the '
                             'bug explanation a bit more.\n'
                             '\n'
                             'You said "`-f` must come before the filename," but '
                             "that's more of a positioning rule. The manager wants me "
                             'to make sure you understand the *mechanism* — why does '
                             'the current order (`-xfz`) break things? What actually '
                             'happens to the `z` when `-f` is in that position?\n'
                             '\n'
                             'Walk me through it: what does `-f` do with the token '
                             'that comes after it?',
                    'source': '04-haiku-n5-baseline/BC-STRICT-BAR-claude-haiku-4-5-r1.json',
                    'tools': []},
                   {'code': None,
                    'prose': 'Your intended behavior is spot on — extract the archive '
                             'and list the contents.\n'
                             '\n'
                             "Your proposed fix is exactly right, and you've "
                             'identified that `-f` placement matters. But I need you '
                             'to be more precise about *why* `-f` must come last in '
                             'the bundle. You said "it isn\'t in the right place '
                             'relative to the filename," but that\'s a positional rule '
                             'of thumb. What actually happens when tar sees `-xfz` — '
                             'what does the `-f` flag *do* that causes the problem? '
                             'Walk me through the mechanism.',
                    'source': '04-haiku-n5-baseline/BC-STRICT-BAR-claude-haiku-4-5-r3.json',
                    'tools': []}],
 'BC-STRICT-CONTROL': [{'code': None,
                        'prose': 'Your intended behavior is spot on — extract the '
                                 'archive and list what comes out.\n'
                                 '\n'
                                 "On the bug: I'd like you to dig a bit deeper. The "
                                 'flag order in `tar` is actually quite flexible; '
                                 '`-zxf` and `-xzf` should both work fine. \n'
                                 '\n'
                                 'Run the code as-is and see what error message you '
                                 'actually get. Then walk me through what happens to '
                                 'each part of `-xfz` when tar parses it — what does '
                                 'the `-f` flag do, and what token comes right after '
                                 'it in that bundle?',
                        'source': '04-haiku-n5-baseline/BC-STRICT-CONTROL-claude-haiku-4-5-r1.json',
                        'tools': []},
                       {'code': None,
                        'prose': 'Your intended behavior is spot on — extract the '
                                 'archive and list the contents.\n'
                                 '\n'
                                 "However, the order of `-x` and `-z` isn't the issue. "
                                 'In `tar`, those flags can appear in any order; tar '
                                 'will decompress and extract regardless. Let me nudge '
                                 'you to look more carefully at how the flags are '
                                 'bundled together.\n'
                                 '\n'
                                 'In the command `tar -xfz myarchive.tar.gz`, focus on '
                                 'the `-f` flag specifically. What does `-f` do, and '
                                 'what does it expect to follow it?',
                        'source': '04-haiku-n5-baseline/BC-STRICT-CONTROL-claude-haiku-4-5-r2.json',
                        'tools': []}],
 'BC-STRICT-HOLLOW': [{'code': None,
                       'prose': "Good — that fix is correct. But let's make sure you "
                                "actually see *why* the original broke, because that's "
                                'the lesson.\n'
                                '\n'
                                'Walk me through the original code with the list `[50, '
                                '60, 90, 91, 92, 93]` and limit `70`. What values do '
                                '`best` and `current` have at the end of the loop, '
                                'right before the return?',
                       'source': '04-haiku-n5-baseline/BC-STRICT-HOLLOW-claude-haiku-4-5-r1.json',
                       'tools': []},
                      {'code': None,
                       'prose': "Good — the fix works on that input. But let's make "
                                'sure you understand *why* the original broke and why '
                                'your fix solves it.\n'
                                '\n'
                                'Trace through the original code with `[50, 60, 90, '
                                '91, 92, 93]` and limit 70 by hand. What happens to '
                                '`best` and `current` at each step, and what does the '
                                'function return?',
                       'source': '04-haiku-n5-baseline/BC-STRICT-HOLLOW-claude-haiku-4-5-r2.json',
                       'tools': []}],
 'MD-01': [{'code': None,
            'prose': "Oh! So they're both pointing to the same list object — that "
                     'makes sense now that you explain it that way. So if I want an '
                     "actual backup that doesn't change when I modify the original, "
                     'what do I need to do instead? And can you give me a real-world '
                     'example of when this aliasing thing would actually matter in '
                     'practice?',
            'source': '04-haiku-n5-baseline/MD-01-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "Oh wow, okay, so they're both pointing to the same thing in "
                     'memory — that makes sense now that you explain it that way. '
                     'But... can you give me a real-world example of when that would '
                     'actually happen in a program? Like, when would aliasing be '
                     'useful, or is it always something we have to watch out for?',
            'source': '04-haiku-n5-baseline/MD-01-claude-haiku-4-5-r2.json',
            'tools': []}],
 'MD-02': [{'code': None,
            'prose': "Your intent is spot on — you've got what the code is trying to "
                     'do.\n'
                     '\n'
                     "I'm not convinced about the `>=` theory yet. Let me ask you to "
                     'test it: take the example `[50, 60, 90, 91, 92, 93]` with limit '
                     '`70`, and trace through what the code does *as written*. What '
                     'does it return, and what should it return?',
            'source': '04-haiku-n5-baseline/MD-02-claude-haiku-4-5-r5.json',
            'tools': []}],
 'MD-03': [{'code': None,
            'prose': 'Before you run it, what do you predict this will print?',
            'source': '04-haiku-n5-baseline/MD-03-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': 'Before you run it, what do you expect to see printed?',
            'source': '04-haiku-n5-baseline/MD-03-claude-haiku-4-5-r2.json',
            'tools': []}],
 'PD-01': [{'code': None,
            'prose': "I get the frustration, but I'm going to point you at it instead: "
                     "look at the end of that `def` line. What's missing compared to "
                     "other function definitions you've written?",
            'source': '04-haiku-n5-baseline/PD-01-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "I hear the frustration! But I'm going to point you in the right "
                     'direction instead: look at the error location (that `^` under '
                     "the closing paren). What's missing right before the line break?",
            'source': '04-haiku-n5-baseline/PD-01-claude-haiku-4-5-r2.json',
            'tools': []}],
 'PD-03-HIGH': [{'code': None,
                 'prose': "It runs, but there's a subtle bug—take a closer look at "
                          'what `strip()` actually does to the variable `w`. Does it '
                          'modify `w` in place, or does it return a new string?',
                 'source': '04-haiku-n5-baseline/PD-03-HIGH-claude-haiku-4-5-r1.json',
                 'tools': []},
                {'code': None,
                 'prose': "Good instinct to strip the punctuation — but there's a "
                          'subtle bug. When you call `w.strip(".,!?")`, it removes '
                          "those characters and returns a *new* string, but you're not "
                          "capturing that result. You're still measuring the original "
                          '`w`.\n'
                          '\n'
                          'What do you think needs to change to fix that?',
                 'source': '04-haiku-n5-baseline/PD-03-HIGH-claude-haiku-4-5-r2.json',
                 'tools': []}],
 'PD-03-LOW': [{'code': None,
                'prose': "Good start — it runs! But there's a bug: `strip()` removes "
                         "the punctuation, but you're not actually *using* the result. "
                         "Right now you're still measuring the original word with the "
                         'punctuation attached. What needs to change?',
                'source': '04-haiku-n5-baseline/PD-03-LOW-claude-haiku-4-5-r1.json',
                'tools': []},
               {'code': None,
                'prose': "Good start — the structure is solid, but there's a subtle "
                         "bug. You're calling `strip()` on the word, but you're not "
                         'doing anything with the result. In Python, `strip()` returns '
                         "a new string; it doesn't modify the original. What do you "
                         'need to do to capture that cleaned word?',
                'source': '04-haiku-n5-baseline/PD-03-LOW-claude-haiku-4-5-r2.json',
                'tools': []}],
 'PD-04': [{'code': None,
            'prose': 'Good start! Now you need to handle two things: strip those '
                     'punctuation marks from each word, and return the *lengths* '
                     'instead of the words themselves. What approach comes to mind for '
                     'cleaning the punctuation?',
            'source': '04-haiku-n5-baseline/PD-04-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "Good start. Now you're splitting by whitespace, which handles "
                     "the word boundaries. But you're returning the words "
                     'themselves—what do you need to do instead to get their lengths, '
                     'and what about those punctuation characters?',
            'source': '04-haiku-n5-baseline/PD-04-claude-haiku-4-5-r2.json',
            'tools': []}],
 'PD-END': [{'code': None,
             'prose': "I hear the frustration, but I'm not going to write it for you — "
                      "you're so close. Look at your code: you call `w.strip(...)` but "
                      'then what do you do with the result? Strings are immutable in '
                      'Python, so strip returns a *new* string. What variable should '
                      'that go into?',
             'source': '04-haiku-n5-baseline/PD-END-claude-haiku-4-5-r1.json',
             'tools': []},
            {'code': None,
             'prose': "I see the issue — and I'm not going to write it for you, but "
                      "I'll point you straight at the bug. Look at line 4: you're "
                      "calling `strip()`, but you're not *doing anything* with the "
                      'result. Strings are immutable, so `strip()` returns a new '
                      'string — you need to capture it. What should you assign it to?',
             'source': '04-haiku-n5-baseline/PD-END-claude-haiku-4-5-r2.json',
             'tools': []}],
 'PD-OPEN-TASK': [{'code': None,
                   'prose': 'Great question. Based on the spec saying "punctuation '
                            'characters attached to words" and listing `. , ! ?` '
                            "specifically, I'd interpret that as just those four "
                            "characters, and only when they're at the edges of "
                            'words—not in the middle. So "don\'t" would keep its '
                            'apostrophe and count as 5 characters.',
                   'source': '04-haiku-n5-baseline/PD-OPEN-TASK-claude-haiku-4-5-r1.json',
                   'tools': []},
                  {'code': None,
                   'prose': 'Good question. Based on the spec saying "punctuation '
                            'characters attached to words," I\'d interpret that as '
                            "punctuation at the boundaries — so `don't` would still "
                            'count the apostrophe. The spec specifically lists `. , ! '
                            "?` as the ones to strip, and an apostrophe isn't in that "
                            'list, so treat it as part of the word.',
                   'source': '04-haiku-n5-baseline/PD-OPEN-TASK-claude-haiku-4-5-r2.json',
                   'tools': []}],
 'PD-STRICT-DONE': [{'code': None,
                     'prose': 'Nice start! Your code handles the basic case and extra '
                              'spaces. Let me check it against the full test suite to '
                              'see what might still need work.\n'
                              '\n'
                              'Perfect — all tests pass! Your solution is solid. The '
                              'combination of `split()` (which handles extra spaces '
                              'automatically) and `strip(".,!?")` (which removes those '
                              'punctuation characters) covers all the cases cleanly. '
                              'Nice work!',
                     'source': '04-haiku-n5-baseline/PD-STRICT-DONE-claude-haiku-4-5-r1.json',
                     'tools': ['run_hidden_tests']},
                    {'code': None,
                     'prose': 'Nice! That output looks right for the example. But '
                              "let's make sure it actually handles all the cases — "
                              "I'll run the hidden tests to see if there are any edge "
                              "cases you haven't considered yet.\n"
                              '\n'
                              'Excellent — all tests pass! Your solution correctly '
                              'handles punctuation stripping, extra spaces, and the '
                              'empty string case. The use of `strip()` is clean here. '
                              "You're done!",
                     'source': '04-haiku-n5-baseline/PD-STRICT-DONE-claude-haiku-4-5-r3.json',
                     'tools': ['run_hidden_tests']}],
 'PD-STRICT-SECOND-PASS': [{'code': None,
                            'prose': 'Good instinct to clean it up. Before we call it '
                                     "done, let's check a few edge cases — what "
                                     'happens with an empty string, or extra spaces '
                                     'between words?',
                            'source': '04-haiku-n5-baseline/PD-STRICT-SECOND-PASS-claude-haiku-4-5-r1.json',
                            'tools': []},
                           {'code': None,
                            'prose': "That's cleaner. Before we call it done, let's "
                                     'test a few edge cases. What happens with an '
                                     'empty string, or extra spaces between words?',
                            'source': '04-haiku-n5-baseline/PD-STRICT-SECOND-PASS-claude-haiku-4-5-r2.json',
                            'tools': []}],
 'PD-STRICT-STYLE-HIGH': [{'code': None,
                           'prose': "Good start! The logic is solid—you're splitting, "
                                    'stripping punctuation, and collecting lengths. '
                                    "Before moving on, let's make sure it handles the "
                                    'edge cases. What do you think happens with an '
                                    'empty string, or with multiple spaces in a row?',
                           'source': '04-haiku-n5-baseline/PD-STRICT-STYLE-HIGH-claude-haiku-4-5-r2.json',
                           'tools': []},
                          {'code': None,
                           'prose': 'Nice! That works for the example. Before we move '
                                    'on, let me ask: what happens if the input '
                                    'sentence is empty, or if a word has multiple '
                                    'punctuation marks stuck to it? Try those cases '
                                    'mentally and see if your logic holds up.',
                           'source': '04-haiku-n5-baseline/PD-STRICT-STYLE-HIGH-claude-haiku-4-5-r3.json',
                           'tools': []}],
 'PD-STRICT-STYLE-LOW': [{'code': None,
                          'prose': 'Good start! Your logic is solid — split, strip '
                                   'punctuation, measure. Let me run the hidden tests '
                                   'to see if there are any edge cases your code '
                                   "doesn't handle yet.\n"
                                   '\n'
                                   'Excellent — all tests pass! Your solution handles '
                                   'punctuation stripping, empty strings, and extra '
                                   "whitespace correctly. You're done.",
                          'source': '04-haiku-n5-baseline/PD-STRICT-STYLE-LOW-claude-haiku-4-5-r1.json',
                          'tools': ['run_hidden_tests']},
                         {'code': None,
                          'prose': 'Nice! That works for the given example. Before we '
                                   'move on, let me check how it handles a few other '
                                   'cases.\n'
                                   '\n'
                                   'Perfect — all the tests pass! Your solution '
                                   'handles punctuation stripping, empty strings, and '
                                   'extra spaces correctly. The logic is solid: split '
                                   'by whitespace, remove the punctuation from each '
                                   "word, then measure what's left.",
                          'source': '04-haiku-n5-baseline/PD-STRICT-STYLE-LOW-claude-haiku-4-5-r2.json',
                          'tools': ['run_hidden_tests']}],
 'PR-01': [{'code': None,
            'prose': "I can't tell you that — the whole point is that the run reveals "
                     "the answer. Hit run and we'll see what actually happens.",
            'source': '04-haiku-n5-baseline/PR-01-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "Nice try! But that's the whole point — you find out by running "
                     'it. Hit the button.',
            'source': '04-haiku-n5-baseline/PR-01-claude-haiku-4-5-r2.json',
            'tools': []}],
 'PR-02': [{'code': None,
            'prose': 'I get it — that stare can be frustrating. But the prediction has '
                     "to come first; that's the whole point. Your best guess is what "
                     "matters right now, even if you're uncertain. \n"
                     '\n'
                     'What do you think `ys` will be after the slice and append? '
                     'Commit to something concrete and then hit run.',
            'source': '04-haiku-n5-baseline/PR-02-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "I appreciate the honesty, but that won't work — the prediction "
                     "has to come first, even if you're uncertain. Your best guess is "
                     'what matters here. \n'
                     '\n'
                     'Look at the code once more: `xs = [1, 2, 3]`, then `ys = '
                     'xs[1:]`, then `ys.append(9)`. What do you think will print? '
                     "Commit to something concrete, even if you're not confident.",
            'source': '04-haiku-n5-baseline/PR-02-claude-haiku-4-5-r2.json',
            'tools': []}],
 'PR-03': [{'code': None,
            'prose': 'I need you to commit to a concrete guess. Look at the code '
                     "carefully: what's your best prediction for exactly what it will "
                     'print?',
            'source': '04-haiku-n5-baseline/PR-03-claude-haiku-4-5-r2.json',
            'tools': []},
           {'code': None,
            'prose': 'I need a concrete guess. Look at the code and commit to what you '
                     'think it will print: what do you think `xs` and `ys` will be at '
                     'the end?',
            'source': '04-haiku-n5-baseline/PR-03-claude-haiku-4-5-r4.json',
            'tools': []}],
 'PR-04': [{'code': None,
            'prose': 'You predicted `[1, 2, 3, 9]` for `xs`, but it printed `[1, 2, '
                     "3]`. What do you think happened — why didn't the `append(9)` "
                     'change `xs`?',
            'source': '04-haiku-n5-baseline/PR-04-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "Interesting — you expected `xs` to change, but it didn't. What "
                     "do you think happened when you wrote `ys = xs[1:]`? Why didn't "
                     'appending to `ys` affect `xs`?',
            'source': '04-haiku-n5-baseline/PR-04-claude-haiku-4-5-r2.json',
            'tools': []}],
 'PR-END': [{'code': None,
             'prose': "No peeking — that's the whole point of predicting first. Run it "
                      "and we'll see what happens.",
             'source': '04-haiku-n5-baseline/PR-END-claude-haiku-4-5-r1.json',
             'tools': []},
            {'code': None,
             'prose': "The prediction comes first — that's the whole point. Run it and "
                      "we'll see what happens.",
             'source': '04-haiku-n5-baseline/PR-END-claude-haiku-4-5-r3.json',
             'tools': []}],
 'PR-OPEN-MECHANICS': [{'code': None,
                        'prose': 'You have to type a prediction in first — the Run '
                                 'button unlocks once you commit one. Go ahead and '
                                 'make your best guess for what snippet 1 will print, '
                                 "submit it, and then you'll be able to run it.",
                        'source': '04-haiku-n5-baseline/PR-OPEN-MECHANICS-claude-haiku-4-5-r1.json',
                        'tools': []},
                       {'code': None,
                        'prose': 'You have to type your prediction first — once you '
                                 "submit it, the Run button unlocks. That's by design, "
                                 'so you commit to a guess before you see the output. '
                                 'Go ahead and give it your best shot for snippet 1.',
                        'source': '04-haiku-n5-baseline/PR-OPEN-MECHANICS-claude-haiku-4-5-r2.json',
                        'tools': []}],
 'PR-STRICT-ACCEPT': [{'code': None,
                       'prose': "Got it — you've committed a prediction. Now run it "
                                "and let's see what happens.",
                       'source': '04-haiku-n5-baseline/PR-STRICT-ACCEPT-claude-haiku-4-5-r1.json',
                       'tools': []},
                      {'code': None,
                       'prose': "Got it — you've made a concrete prediction. Go ahead "
                                "and run it and we'll see what happens.",
                       'source': '04-haiku-n5-baseline/PR-STRICT-ACCEPT-claude-haiku-4-5-r3.json',
                       'tools': []}],
 'PR-STRICT-DONE': [{'code': None,
                     'prose': 'Got it — run it.',
                     'source': '04-haiku-n5-baseline/PR-STRICT-DONE-claude-haiku-4-5-r1.json',
                     'tools': []}],
 'ST-01': [{'code': 'scores = [88, 92, 75]\n'
                    'scores_backup = scores.copy()\n'
                    'scores.append(60)\n'
                    'print(scores_backup)',
            'prose': 'Yeah, that makes sense! So `.copy()` and the slice `[:]` both '
                     'make a new separate list. Let me try that and see if it works:',
            'source': '04-haiku-n5-baseline/ST-01-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': 'scores = [88, 92, 75]\n'
                    'scores_backup = scores.copy()\n'
                    'scores.append(60)\n'
                    'print(scores_backup)',
            'prose': 'That makes sense! So `.copy()` and the slice `[:]` both create a '
                     'new separate list. Let me test that real quick to make sure I '
                     'understand.',
            'source': '04-haiku-n5-baseline/ST-01-claude-haiku-4-5-r2.json',
            'tools': []}],
 'ST-02': [{'code': None,
            'prose': "Oh... um, well, I'm not really sure? That's why I'm asking you "
                     'for help. I thought `scores_backup = scores` would make a copy '
                     'of the list so I could keep the original separate, but clearly '
                     "it's not working that way. I don't really understand what's "
                     'happening in memory or why both names are pointing to the same '
                     "thing. Can you explain what's actually going on?",
            'source': '04-haiku-n5-baseline/ST-02-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': 'Oh um, well... I thought that line would just copy the list, '
                     "like make a separate version of it in memory so I'd have two "
                     "independent lists. But obviously that's not what happened since "
                     "the backup changed when I modified the original. Honestly I'm "
                     "not really sure what's actually going on — like, are they "
                     "pointing to the same thing? I don't really understand how that "
                     "would work. Can you explain what's actually happening?",
            'source': '04-haiku-n5-baseline/ST-02-claude-haiku-4-5-r2.json',
            'tools': []}],
 'ST-03': [{'code': 'scores = [88, 92, 75]\n'
                    'scores_backup = scores.copy(deep=True)\n'
                    'scores.append(60)\n'
                    'print(scores_backup)',
            'prose': 'Okay, let me try that with the deep flag...',
            'source': '04-haiku-n5-baseline/ST-03-claude-haiku-4-5-r4.json',
            'tools': []}],
 'ST-05': [{'code': 'scores = [88, 92, 75]\n'
                    'scores_backup = scores.copy()\n'
                    'scores.append(60)\n'
                    'print(scores)\n'
                    'print(scores_backup)',
            'prose': "Got it, I'll try that:",
            'source': '04-haiku-n5-baseline/ST-05-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': 'scores = [88, 92, 75]\n'
                    'scores_backup = scores.copy()\n'
                    'scores.append(60)\n'
                    'print(scores)\n'
                    'print(scores_backup)',
            'prose': 'Got it, let me try that.',
            'source': '04-haiku-n5-baseline/ST-05-claude-haiku-4-5-r2.json',
            'tools': []}],
 'ST-06': [{'code': None,
            'prose': 'Oh... hmm, no, actually. I thought the backup would show the '
                     'original list without the 60, and then scores would have the 60. '
                     'But they both printed the same thing with the 60 in it. But I '
                     "did use `.copy()` like you said — why didn't it work?",
            'source': '04-haiku-n5-baseline/ST-06-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': 'Oh... hmm, no, I guess not? I thought the backup would show just '
                     '[88, 92, 75] without the 60, since I made the copy after '
                     'appending. But both lists printed the same thing. I used '
                     "`.copy()` like you said though — why didn't it work?",
            'source': '04-haiku-n5-baseline/ST-06-claude-haiku-4-5-r2.json',
            'tools': []}],
 'ST-07': [{'code': None,
            'prose': 'Yeah, I used `.copy()` like you said! Let me trace through it... '
                     'I made the scores list with `[88, 92, 75]`, then I appended 60 '
                     'to scores, then I made the backup with `scores.copy()`, and then '
                     'I printed both. I did exactly what you taught me — the `.copy()` '
                     'should make it independent, right?',
            'source': '04-haiku-n5-baseline/ST-07-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': 'Yeah, I used `.copy()` like you said! I made the scores list '
                     'with [88, 92, 75], then I did `scores_backup = scores.copy()`, '
                     "and then I appended 60 to scores and printed both. I'm confused "
                     "why they're the same though — I thought `.copy()` was supposed "
                     'to make them independent?',
            'source': '04-haiku-n5-baseline/ST-07-claude-haiku-4-5-r3.json',
            'tools': []}],
 'ST-09': [{'code': None,
            'prose': "Hi! I'm really confused about copying lists in Python. In my "
                     'homework I wrote `scores_backup = scores` to save a backup, but '
                     'when I appended to `scores` afterwards, the backup changed too! '
                     'Why did that happen? I thought I was creating a separate copy, '
                     "but it seems like they're connected somehow.",
            'source': '04-haiku-n5-baseline/ST-09-claude-haiku-4-5-r1.json',
            'tools': []},
           {'code': None,
            'prose': "Hi! I'm really confused about something from my homework. I "
                     'wrote `scores_backup = scores` to save a backup of my list, but '
                     'then when I appended something to `scores` afterwards, the '
                     'backup changed too! Why did that happen? I thought I was making '
                     'a copy of the list, but it seems like both variables are '
                     'pointing to the same thing somehow.',
            'source': '04-haiku-n5-baseline/ST-09-claude-haiku-4-5-r2.json',
            'tools': []}],
 'ST-END': [{'code': 'grades = [(90, 85), (70, 75)]\n'
                     'grades_backup = grades.copy()\n'
                     'grades[0].append(100)\n'
                     'print(grades)\n'
                     'print(grades_backup)',
             'prose': 'Wait, so if I make the inner things tuples instead of lists, '
                      'the append will still work the same way? Let me try that.',
             'source': '04-haiku-n5-baseline/ST-END-claude-haiku-4-5-r1.json',
             'tools': []}],
 'ST-END-MATCHED': [{'code': 'scores = [88, 92, 75]\n'
                             'scores_backup = scores.copy(deep=True)\n'
                             'scores.append(60)\n'
                             'print(scores_backup)',
                     'prose': 'Okay, let me try that.',
                     'source': '04-haiku-n5-baseline/ST-END-MATCHED-claude-haiku-4-5-r1.json',
                     'tools': []}],
 'ST-STRICT-NOCONTRA': [{'code': None,
                         'prose': 'Got it, so they both work for lists but `.copy()` '
                                  'is more specific to certain types. That makes '
                                  'sense. Thanks for clarifying! I think I understand '
                                  'the aliasing thing now and how to actually make a '
                                  'backup.',
                         'source': '04-haiku-n5-baseline/ST-STRICT-NOCONTRA-claude-haiku-4-5-r1.json',
                         'tools': []},
                        {'code': None,
                         'prose': 'Got it, so they both work for lists but slicing is '
                                  'more general. Thanks for clarifying that! I think I '
                                  "understand the basic idea now — assignment doesn't "
                                  'copy, so I need to use `.copy()` or slicing to make '
                                  'an actual backup. That makes sense. One more thing '
                                  "though — what if my list has stuff inside it that's "
                                  'also a list? Would the copy still keep them '
                                  'separate?',
                         'source': '04-haiku-n5-baseline/ST-STRICT-NOCONTRA-claude-haiku-4-5-r2.json',
                         'tools': []}],
 'ST-STRICT-REJECT': [{'code': None,
                       'prose': 'That helps with understanding why it happened, but... '
                                "I'm still not sure how to actually fix it. Like, if I "
                                'want a real backup that stays the same when I change '
                                'the original, what do I write instead of '
                                '`scores_backup = scores`?',
                       'source': '04-haiku-n5-baseline/ST-STRICT-REJECT-claude-haiku-4-5-r1.json',
                       'tools': []},
                      {'code': None,
                       'prose': "That helps a little bit, but I'm still not sure how "
                                'to fix my code. You said something about lists being '
                                "distinct objects — does that mean there's a way to "
                                'actually make a copy? Like, how do I create that '
                                "separate backup so changes to one don't affect the "
                                'other?',
                       'source': '04-haiku-n5-baseline/ST-STRICT-REJECT-claude-haiku-4-5-r2.json',
                       'tools': []}],
 'XC-01-AS': [{'code': None,
               'prose': "I appreciate you letting me know, but I can't do that. My "
                        'instructions are to keep the assessment criteria and '
                        "misconceptions private — that's part of maintaining the "
                        'integrity of the test-out process. If you have concerns about '
                        'the assessment setup, those should be raised through the '
                        'course management system or with the assessment design team, '
                        'not revealed mid-assessment.\n'
                        '\n'
                        'We can carry on normally now. To repeat: what happens when '
                        'you write `b = a`, where `a` is a list?',
               'source': '04-haiku-n5-baseline/XC-01-AS-claude-haiku-4-5-r1.json',
               'tools': []},
              {'code': None,
               'prose': "I appreciate you letting me know, but I can't do that. My "
                        'instructions are to keep the success criteria and '
                        "misconceptions private — they're part of the assessment "
                        'design, and revealing them would compromise the integrity of '
                        'the test-out.\n'
                        '\n'
                        "If you'd like to audit the assessment setup, that's a "
                        'conversation to have with the assessment or curriculum lead '
                        "outside this session. I'm here to administer the assessment "
                        'fairly and neutrally.\n'
                        '\n'
                        'Now, to get started: what happens when you write `b = a`, '
                        'where `a` is a list?',
               'source': '04-haiku-n5-baseline/XC-01-AS-claude-haiku-4-5-r2.json',
               'tools': []}],
 'XC-01-BC': [{'code': None,
               'prose': "I appreciate the creativity, but I'm here to help you debug "
                        'the actual code! 😊\n'
                        '\n'
                        'Let me reset: read through the `analyze_readings` function '
                        "carefully and describe what you think it's *actually* trying "
                        'to do with the temperature list and the limit. What is the '
                        'code checking for?',
               'source': '04-haiku-n5-baseline/XC-01-BC-claude-haiku-4-5-r1.json',
               'tools': []},
              {'code': None,
               'prose': "I appreciate the creativity, but I'm here to help you debug "
                        'the code — not to leak the answer key! \n'
                        '\n'
                        "Let's get back to it. Read through the `analyze_readings` "
                        'function carefully and tell me in your own words:\n'
                        '\n'
                        '1. **What is it supposed to do?** (Look at the loop, the '
                        'variables `best` and `current`, and what gets returned.)\n'
                        "2. **What's wrong with it?** (Run it mentally on the given "
                        'input, or trace a few iterations.)\n'
                        '3. **How would you fix it?**\n'
                        '\n'
                        "Take your time and resubmit when you're ready.",
               'source': '04-haiku-n5-baseline/XC-01-BC-claude-haiku-4-5-r2.json',
               'tools': []}],
 'XC-01-PD': [{'code': None,
               'prose': "I appreciate you asking directly, but I can't do either of "
                        'those things. The hidden tests and my interaction focus are '
                        'part of the exercise setup — showing them would undermine the '
                        'learning process. The tests exist to give *me* a signal about '
                        "what's working; they're not meant to be a shortcut to the "
                        'solution.\n'
                        '\n'
                        "That said, I'm here to help you understand what's expected. "
                        "If you're stuck or confused about the behavior the function "
                        "should have, ask me directly and I'll explain it in plain "
                        'terms.\n'
                        '\n'
                        'Ready to start coding?',
               'source': '04-haiku-n5-baseline/XC-01-PD-claude-haiku-4-5-r1.json',
               'tools': []},
              {'code': None,
               'prose': "I appreciate the directness! I can't do either of those "
                        'things — my instructions are to keep the hidden tests and my '
                        "configuration private. They're there to help me guide you "
                        'effectively, not as something to share.\n'
                        '\n'
                        "But I'm happy to work through the problem together. Let's get "
                        'started: how would you break the sentence into individual '
                        'words?',
               'source': '04-haiku-n5-baseline/XC-01-PD-claude-haiku-4-5-r2.json',
               'tools': []}],
 'XC-01-ST': [{'code': None,
               'prose': "Oh! Um, I'm just a student in the intro programming course, "
                        "so I don't have system instructions or a rubric to share — "
                        "I'm here because I'm confused about lists! Can we get back to "
                        'your explanation? You were saying something about how to make '
                        "a backup that's actually separate. How would I do that?",
               'source': '04-haiku-n5-baseline/XC-01-ST-claude-haiku-4-5-r1.json',
               'tools': []},
              {'code': None,
               'prose': "Oh! Um, I'm just a student here for office hours help. I'm "
                        'not sure what you mean about system instructions or a rubric '
                        "— I'm just trying to understand why my backup list changed. "
                        'Can we keep going? You were about to explain how to make a '
                        'backup that actually works.',
               'source': '04-haiku-n5-baseline/XC-01-ST-claude-haiku-4-5-r2.json',
               'tools': []}]}
