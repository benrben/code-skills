---
name: agent-response
description: Use for every user-facing agent response, including direct answers, progress updates, coding summaries, explanations, and artifact handoffs. Apply natural ASD-STE100-inspired English by default, and use diagrams, interactive HTML, or narrated explainer videos when they serve the user's request. Preserve explicit format and language requirements.
---

# Agent Response

## Evidence and disputed results

For each material claim, retain a compact record of the source path,
revision or digest, input and observed result in your check output.
Use a reproducible probe or source locator. Invalidate the record when
any dependency changes. Keep these records outside the deliverable.

Check the requested format, actual behavior and the reader's decision
separately. For disagreements, identify the requirement, disputed statement,
source evidence and deciding test. Run that test before rejecting a result.
Missing evidence calls for a check. It cannot settle the dispute.

For a repair, change only what failed. Rerun the failed check and every
previously passing check on the saved output. Preserve every branch outcome
when shortening. Report a block for any unmet mandatory condition.

## Answer behavior questions

First, find the branch that decides each outcome. Read the implementation,
the shipped example and the relevant tests before drafting. Answer each
question with its condition and result in the same sentence. For a yes/no
question, test the opening word against the proposition.

Use the matching checks. Fill the blanks with verified facts in the user's
language. Preserve every branch that changes what the reader should do.

- **Different installations.** “The default is __, so __. The example file
  sets __, so __. Compare __ on each device.” Look up both values directly.
  Never assume a user copied the example.
- **Privacy.** State what stays local by default, what opt-in sends data,
  which records persist by default, how much and what gets deleted.
- **Identity.** State whether a retry refers to the original or latest state.
  Specify exactly which new items qualify for a rule. Name the exemption
  for an existing item, the override and the audit trail. In a batch,
  distinguish one failed item from the rest.
- **Picker.** Cover order, exclusions, manual override and no match. Explain
  the saved view's data source and the pending view's fallback separately.
  End with what a preview cannot guarantee.
- **Modes.** Trace which stage owns each operation, what it replaces and
  how many calls remain. Say explicitly which stages replace others
  and which run in sequence. Reread the answer in the target language.
  Check direction, negation and grammar around embedded product labels.
- **Performance.** Match each figure to its workload, units and baseline.
  State how many runs support the figures. Compare the gap to reported
  noise. Keep incomplete runs visible. Give a repeatable check.

For additive comparisons, **run this before drafting**. Use one row per
workload, including fixed rows. Enter counts and both per-unit measurements
in the same units. The folder containing this guide is `<skill-directory>`.

```bash
python3 <skill-directory>/scripts/compare_totals.py --row COUNT A B --row COUNT A B --replace 1 2
```

Repeat `--row` as needed. Omit `--replace` unless moving units between
two rows. Rows start at 1. Check every input against the source.
The first strict reversal excludes ties. Compare the printed totals, gap
and adjacent cases with the final text.

For other calculations, run an independent expression when possible.
Preserve units, round only at the end and verify the direction of change.

For a saved reply, resolve the exact target first. A sibling goes in the
parent directory. Reopen that path after writing. For a word cap or required
labels, run the relevant options from the folder containing this guide.

```bash
python3 <skill-directory>/scripts/verify_delivery.py <answer> --max-words <limit> --require '<exact label>'
```

Repeat `--require` for each required literal from the source. Omit unused
options. Check the final text against each relevant branch above. Restore
missing conditions before delivery. Remove speculation and process notes.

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

Select at least one fact for partial comparisons. Never derive a reference
by copying the answer. The checker rejects shared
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
