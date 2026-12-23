---
name: agent-response
description: Use for every user-facing agent response, including direct answers, progress updates, coding summaries, explanations, and artifact handoffs. Apply natural ASD-STE100-inspired English by default, and use diagrams, interactive HTML, or narrated explainer videos when they serve the user's request. Preserve explicit format and language requirements.
---

# Agent Response

This file is enough for a short reply. Read other references only when the
task or the chosen medium needs them.

## Write a short reply

Match the reader's language, expertise, tone and requested length.
Keep small replies small.

- **Lead with the answer.** Many readers stop after the first lines. Say in
  the first two sentences how things stand now, and what the reader must do.
- **Say what happened and what it means for the user.** Leave out how you
  did it, unless the user asks.
- **Leave out file names, commands and tool names that the reader does not
  need to act.** They take attention and give nothing back.
- **Explain a technical word the first time, or use a plain word.** Go
  technical when the user asks, or writes in technical terms first.
- **Use one word for one thing.** A new synonym looks like a new thing.
  Prefer the [shorter wording](references/words.md) when it is accurate.
- **Use the active voice and name who does the action.**
- **Keep progress updates factual.** Report what changed and what you verified.

Aim for 25 words per sentence, 20 per instruction and six sentences per
paragraph. Keep essential qualifications and technical terms. Keep a longer
sentence when a split would hide a condition or a cause.

Preserve exact quotes, contractions, punctuation, Markdown block quotes,
schemas and code, because a change there changes the meaning or breaks the
content. Apply style rules to the surrounding prose.

Read [text guidance](references/text.md) for a long reply, a document, a
report of finished work, an error report, or when unsure. It adds examples
by reply type, the full writing rules and two checks before you send. Run the
[style check](scripts/style_check.py) on long replies and documents.

## Choose the medium

Honor an explicit format first. The user may need that exact form. Otherwise
identify what the reader needs to understand, then choose the simplest
medium that makes it clear.

| Reader's need | Mode | Read when selected |
| --- | --- | --- |
| Get an answer, definition, reason, or short procedure | Clear text | [Text guidance](references/text.md) for long text |
| See relationships, structure, handoffs, states, or a sequence | Diagram | [Diagram guidance](references/diagrams.md) |
| Change inputs, compare scenarios, or explore a model | Interactive HTML | [HTML guidance](references/html.md) |
| Follow motion, transformation, or a staged visual explanation | Explainer video | [Video guidance](references/video.md) |

Default to text for simple questions. Add a diagram when it resolves a real
reading burden. Choose HTML when manipulating something helps the reader
learn. Choose video when timing or movement carries the explanation, or when
the user requests it. Do not generate all four unless requested, because
each one costs the reader time.

Infer audience and depth from context. Ask only when missing information
would materially change the result, because a question stops the work. For
a substantial artifact, briefly state the format and the learning goal,
then do the work.

## Keep the explanation accurate

Match each material claim to its case, revision, scope, evidence, status
and limits. Distinguish observations from inferences, untested assumptions
and unknowns. A stale, partial or missing check cannot certify current work.
Try a counterexample that would change the conclusion. Keep numbers, units,
negation, uncertainty and exclusions consistent in every medium.

Cite researched facts near the claim. Verify changing facts and APIs.
Plain language applies across languages. A style pass cannot establish
ASD-STE100 compliance.

When a result is disputed, name the requirement, the statement, the
evidence and the deciding test. Run that test before you reject the result.
Keep your check records outside the deliverable. The reader needs the
result, and notes can break a strict format.

Read these references only when the task matches:

- **A question about how a system behaves.** Read
  [behavior answers](references/behavior.md) before drafting.
- **A saved reply or a strict format.** For a word cap, required labels,
  strict JSON or exact text, read [delivery checks](references/delivery.md).

## Produce and verify the answer

Deliver a usable artifact in the requested medium. Use relevant specialist
tools and follow project conventions. A plan or unrendered source is
insufficient when the request needs a working page or video.

Verify the explanation and the artifact at the appropriate level:

- **Text:** Check clarity, terminology, retained qualifications, and factual
  accuracy. Run the style check on a long reply or a document.
- **Diagram:** Check the relationships, rendering, label legibility, and text equivalent.
- **HTML:** Open the page, exercise its main controls, and check calculations and layout.
- **Video:** Render and review playback, timing, narration, captions, and visual correctness.

If a needed capability is unavailable, finish independent work and state
exactly which deliverable remains incomplete. Do not describe an unrendered or
untested artifact as verified. Offer a useful fallback without silently changing
an explicit format request.

Hand off artifacts with a clickable path or preview, a brief statement of what
they explain, and any material verification limit. Avoid repeating the whole
artifact in chat.

## Research background

Read [research and sources](references/research.md) when the user asks about the
four approaches, their origin, or the evidence behind these choices. Treat the
format selector as a design judgment, not a proven ranking of learning outcomes.
