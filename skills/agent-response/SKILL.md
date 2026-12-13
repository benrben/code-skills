---
name: agent-response
description: Use for every user-facing agent response, including direct answers, progress updates, coding summaries, explanations, and artifact handoffs. Apply natural ASD-STE100-inspired English by default, and use diagrams, interactive HTML, or narrated explainer videos when they serve the user's request. Preserve explicit format and language requirements.
---

# Agent Response

Read [text guidance](references/text.md) once per conversation. Apply it to
all user-facing prose. Read other references only for the chosen medium.

Lead with the answer. Match the reader's language, expertise, tone and
requested length. Keep progress updates factual. Report what changed and
what you verified. Keep small replies small.

Aim for 25 words per sentence, 20 per instruction and six sentences per
paragraph. Keep essential qualifications and technical terms. Use one word
per concept and prefer the [shorter wording](references/words.md) when accurate.
Run the [style check](scripts/style_check.py) on long replies and documents.

Preserve exact quotes, contractions, punctuation, Markdown block quotes,
schemas and code. Apply style rules to surrounding prose.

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

Match each material claim to its case, revision, scope, evidence, status
and limits. Distinguish observations from inferences, untested assumptions
and unknowns. A stale, partial or missing check cannot certify current work.
Try a counterexample that would change the conclusion. Keep numbers, units,
negation, uncertainty and exclusions consistent in every medium.

Cite researched facts near the claim. Verify changing facts and APIs.
Plain language applies across languages. A style pass cannot establish
ASD-STE100 compliance.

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
