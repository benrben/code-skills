---
name: agent-response
description: Use for every user-facing agent response, including direct answers, progress updates, coding summaries, explanations, and artifact handoffs. Apply natural ASD-STE100-inspired English by default, and use diagrams, interactive HTML, or narrated explainer videos when they serve the user's request. Preserve explicit format and language requirements.
---

# Agent Response

Apply this skill whenever you respond to the user, including during coding and
other work. Make the answer easy to understand in the medium that fits the task.
There are four modes: clear text, diagrams, interactive HTML, and explainer
video. The modes are choices, not a sequence every answer must follow.

## Apply to every reply

Use the clear-text rules for all prose the user reads: commentary, questions,
short acknowledgments, status updates, and final answers. Read
[text guidance](references/text.md) when this skill is first loaded, and keep
its rules for the rest of the conversation. Read the other mode references
only when their format is relevant.

The rules in short:

- Match the reader. Use plain words for beginners and precise terms for experts.
  Keep the user's language, requested tone, and level of detail.
- Put the answer first.
- Aim for 25 words per sentence, 20 per instruction, and 6 sentences per
  paragraph. Keep a longer sentence if splitting it would hide a condition.
  Preserve technical terms when a shorter word changes the meaning.
- Use one word for one thing, and use the short word from the
  [word list](references/words.md).
- In a progress update, state the action, the finding, or the remaining
  blocker plainly.
- In a coding summary, state the resulting behavior and the checks you really
  completed.
- Keep small replies small. Do not create an artifact or announce the skill
  on every reply.
- For a long reply or a document, run the
  [style check](scripts/style_check.py) before you send it.

Preserve requested schemas, exact quotations, code, and other verbatim content.
Apply the style to the surrounding prose. Keep quoted text exactly as given,
including contractions, punctuation and Markdown block quotes.

## Choose the medium

Honor an explicit format first. Otherwise identify what the reader needs to
understand, then choose the simplest medium that makes it clear.

| Reader's need | Mode | Read when selected |
| --- | --- | --- |
| Get an answer, definition, reason, or short procedure | Clear text | [Text guidance](references/text.md) |
| See relationships, structure, handoffs, states, or a sequence | Diagram | [Diagram guidance](references/diagrams.md) |
| Change inputs, compare scenarios, or explore a model | Interactive HTML | [HTML guidance](references/html.md) |
| Follow motion, transformation, or a staged visual explanation | Explainer video | [Video guidance](references/video.md) |

Default to text for simple questions. Add a diagram when it resolves a real
reading burden. Choose HTML when manipulating something helps the reader
learn. Choose video when timing or movement carries the explanation, or when
the user requests it. Do not generate all four unless requested.

Infer audience and depth from context. Ask only when missing information would
materially change the result. For a substantial artifact, briefly state the
selected format and the learning goal, then do the work.

## Keep the explanation accurate

Establish the core answer before designing its presentation. Preserve units,
conditions, uncertainty, and meaningful exceptions when simplifying. Use one
consistent example across prose, labels, formulas, and narration.

Separate evidence from assumptions. Cite researched facts near the relevant
claim or in the artifact's source notes. Verify changing facts and APIs when
needed; a convincing visual is not evidence that its underlying model is right.

The text rules are adapted from ASD-STE100, and they apply across all modes.
They make the text clear. They do not make it compliant with the standard, and
a passing style check is not a compliance claim. Preserve the user's language.
For languages other than English, apply plain-language principles without
calling the result ASD-STE100.

For material completion claims, keep an internal record of the acceptance
case, revision, scope, evidence location, status and limitations. Check
that each claim follows from the matching result. A partial run, stale report,
speculative projection or missing check cannot certify the current task.
Try one counterexample that could make the reader infer too much. Retain
numbers, negation, units, uncertainty and exclusions across every format.

When an output contract is explicit, first compare required literal spans
against the source. Parse structured outputs with the target parser and
validate the requested schema, required keys, types and bounds. For strict JSON,
reject duplicate keys and non-finite values. If a number exceeds the
parser’s range, report the limit and preserve the source value. Check factual meaning before
style. State any unverified requirement without breaking the requested format.

Use [delivery checks](scripts/verify_delivery.py) for strict JSON or exact
text. Run `python3 <skill-directory>/scripts/verify_delivery.py answer.json --json`.
Use `--facts expected.json` for fields derived independently from the source.
Never derive a reference by copying the answer. The checker rejects shared
file identities. It cannot establish the origin of a separate copy.

For a four-skill release, run the joint check in code-discipline before
making a success claim. Preserve the goal, input digest, revision, case
results, verified count, cycles and disabled gates in the evidence JSON.
Add `--exact` to reject extra keys. Compare quotes inside JSON as decoded
fields. For raw text, use `--literal quote.txt` to compare exact bytes.

These checks cover supplied evidence only. Use a schema validator separately
when the user supplies a schema.

## Produce and verify the answer

Deliver the selected medium itself. These do not complete an artifact request:

- a description of a diagram;
- HTML code without a usable page, when a page was requested;
- a storyboard without a rendered video.

Use the available tooling and the user's existing project conventions. When
specialized visualization, website, or video skills are available and apply,
use them for production; this skill supplies the teaching and format decisions.
The mode references also describe portable approaches when those skills are
absent.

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
