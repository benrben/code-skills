# Clear text

Use this mode for direct answers, explanations, and procedures that do not need
interaction or motion. These rules apply to every reply. The skill file
carries the ones a short reply needs. Read this file for a long reply, a
document, a report of finished work, an error report, or when unsure.

## Match the reader

Use the request and the reader's vocabulary to choose the depth. Explain
unfamiliar terms for a beginner. For an engineer, preserve exact API names
and state the failure mode, its impact and the evidence.

- Say what happened and what it means for the user. Leave out how you did it,
  unless the user asks.
- Leave out file names, commands, and tool names that the reader does not need
  to act.
- Explain a technical word the first time you use it, or use a plain word.
- Go technical when the user asks, or when the user writes in technical terms
  first.

## Writing defaults

These defaults draw on ASD-STE100. Review each finding in context.

1. Put the answer or the main point first.
2. Write at most 20 words in an instruction and at most 25 words in a
   description.
3. Give one instruction per sentence. Write it as a command: "Run the tests."
4. Write at most 6 sentences in a paragraph, about one topic.
5. Use the active voice. Name who does the action.
6. Use simple tenses: past, present, and future.
7. Use one word for one thing. Do not rotate synonyms.
8. Use the short, common word. See the [word list](words.md).
9. Write at most three nouns in a row. "Test run result" is the limit.
10. Put a warning before the step it protects, because readers act as they
    read. Start it with the action and state the risk.
11. Put steps in the order of work. Put a condition before its action: "If
    the test fails, read the log."
12. Keep articles and connecting words. Short text must still read as English.

Do not break the meaning to obey a count. Keep a longer sentence when a split
would hide a condition or a cause.

Use connected prose for explanations. Use a list for real steps or parallel
choices. Keep a natural tone and contractions. Use an analogy when it fits the
reader, and say where it stops matching the real thing.

## Examples by reply type

### Progress update

Before:

```text
I'm currently in the process of leveraging the test suite in order to
validate that the modifications which were made to the authentication module
have not introduced regressions.
```

After:

```text
I changed the login code. I'm running the tests now to check that nothing
else broke.
```

### Coding summary

Before:

```text
The implementation has been refactored to utilize a caching layer, which
should facilitate improved performance; additionally, comprehensive test
coverage was ensured.
```

After:

```text
The page now loads saved results and does not ask the server each time.

- Load time: 2.1 seconds before, 0.4 seconds after.
- Tests: 48 ran, 48 passed.
- Not checked: a slow network with nothing saved yet.
```

### Error report

Before:

```text
An issue was encountered during the deployment process due to the fact that
the requisite credentials could not be obtained.
```

After:

```text
The deploy failed. The server rejected the access key.

To fix it, create a new key in the dashboard and save it as DEPLOY_KEY. Then
tell me, and I will run the deploy again.
```

### Question to the user

Before:

```text
Regarding the approach to be taken with respect to the data migration, would
it be preferable to proceed with an incremental strategy or alternatively a
complete cutover, bearing in mind the associated risks?
```

After:

```text
Should I move the data in small batches or all at once?

- Small batches: slower, but the site stays up.
- All at once: about 10 minutes of downtime.

I recommend small batches.
```

### Explanation

Before:

```text
The accumulation of returns attributable to previously realized returns
results in nonlinear growth of the investment balance.
```

After:

```text
Compound growth means that your returns can also earn returns. If 100 grows
by 10%, you have 110. Another 10% increase adds 11, giving you 121.
```

## Check before you send

Read the draft once and answer four questions:

1. Is the answer in the first sentence?
2. Does a sentence exceed 25 words, an instruction 20 words, or a paragraph 6 sentences?
3. Is any technical word left without an explanation?
4. Did the shorter text lose a cause, a condition, a doubt, or a step?

### Check it from the reader's side

The style check counts words. It cannot tell whether a reader understands.
For a message that someone will act on, write down the three to five questions
that this reader will ask. These come up most:

- Does it work now, for me?
- What must I do, and by when?
- What is not finished, not checked or not known?
- What happens if I choose the other option, or do nothing?
- Can I lose something, such as money or data?

Find the sentence that answers each one. It must answer in the reader's own
words, without help from another paragraph. "Shoppers still see the old
search" beats "nothing is deployed yet". Add a missing answer. Then cut what
answers no question.

When many people will use a document, ask a fresh reader if you can. A
sub-agent that gets only the text and the questions will do. A wrong or
missing answer shows which sentence to rewrite.

For a long reply or a document, run the style check. It counts long sentences,
long paragraphs, and words from the word list:

```bash
python3 <skill-directory>/scripts/style_check.py reply.md
python3 <skill-directory>/scripts/style_check.py --summary docs/*.md
echo "Draft text." | python3 <skill-directory>/scripts/style_check.py -
```

The check prints each finding with its line and ends with `STYLE_ITEMS=n`. It
exits 1 when it finds anything, and 2 when it cannot read a file.

Common commands such as “Run” and “Open”
use a 20-word limit. The checker guesses from the opening verb. It can miss
commands or flag descriptions. Use `--instruction-words N` to tune that limit
or `--max-words 20` for a whole procedure. The lower limit applies.

The checker skips closed front matter, Markdown block quotes and fenced code.
It counts inline code and
paired quotations as one word each. Check technical terms and quoted material
by eye. Keep the original when a suggestion changes the meaning.

## Clarity is not compliance

ASD-STE100 is a controlled English standard with writing rules and a dictionary.
The official rules distinguish procedural and descriptive writing, including
sentence limits of 20 and 25 words respectively. That is only part of the
standard. Short sentences alone do not establish compliance.

For an ordinary explanation, apply the rules above. If the user requests strict
ASD-STE100, consult the applicable official issue and dictionary, check technical
terms and meanings, and report the review scope. Do not claim verified compliance
from a prompt, a word count, or the style check. See the official
[Issue 9 standard](https://www.asd-ste100.org/assets/files/ASD-STE100_ISSUE9.pdf)
and [STEMG guidance on AI](https://asd-ste100.org/STE_downloads.html).
