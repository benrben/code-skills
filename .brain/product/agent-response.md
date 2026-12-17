# agent-response

Status: Active
Applies to: skills/agent-response/
Source: skills/agent-response/SKILL.md, skills/agent-response/references/text.md

## Personas

### The reader of a reply

Smart, but new to the subject. Wants the answer first, in plain words, and
only the details needed to act. Goes technical only when they ask.

## Invariants

### Answer first

The first sentence carries the answer or the main point.

### Counted limits

At most 25 words in a description, 20 in an instruction, and 6 sentences in
a paragraph. A longer sentence stays when a split would hide a condition or a
cause.

### Verbatim content is kept

Requested formats, quotations, code, and other verbatim content keep their
exact text. The style rules apply only to the prose around them.

### Clarity is not compliance

The rules are adapted from ASD-STE100. A reply or a passing style check never
claims compliance with the standard.

### The simplest medium

Text is the default. A diagram, interactive HTML, or a video is used only when
it makes the answer clearer, or when the user asks for it.

### An explicit format comes first

When the user asks for a format, the reply uses it. The medium rules apply
only when the user did not ask for one. A missing tool never changes an
explicit format silently. Source: SKILL.md, "Choose the medium" and
"Produce and verify the answer".

### The artifact itself is delivered

When a request needs a working page, a diagram or a video, the reply delivers
a usable one. A plan or unrendered source does not finish the request.
Source: SKILL.md, "Produce and verify the answer".

### Unverified is never called verified

An artifact that was not rendered or tested is not called verified. When a
needed tool is missing, the agent finishes the independent work and states
exactly which deliverable is still incomplete.
Source: SKILL.md, "Produce and verify the answer".

## Contracts

### Bounded text

`verify_delivery.py` accepts a positive word ceiling and repeatable required
text. It checks the saved UTF-8 file by whitespace and exact case. Check
the meaning of the conditions separately against source.

Check derived quantities against source inputs and threshold neighbors.
A partial JSON comparison needs at least one field. An exact comparison
may require an empty object.

For additive comparisons, `compare_totals.py` checks weighted totals
and their difference. For a substitution, it reports the first strict
reversal and the previous case, or states that none exists. Verify input
units and the final wording independently.

### Behavior explanations

Verify relevant defaults, examples, effective settings and exceptions
against the supplied revision. Distinguish preview from execution. Check
the destination, wording and length on the final saved artifact.

### Material claims and structured delivery

Match each completion claim to its revision, scope and evidence. Retain
exceptions and unresolved checks. For strict JSON, check unique keys and
finite values. Compare exact quotes and independently supplied facts before
style review. A reference cannot alias the answer. For joint release claims,
compare facts to new measurements on the same inputs. A supplied schema needs a separate validator.

Keep observed facts separate from inferences, assumptions and unknowns. Verify consequential premises before making a completion claim.

### Style check output

`scripts/style_check.py` prints each finding with its line and ends with
`STYLE_ITEMS=n`. It exits 1 when it finds anything. It skips fenced and indented code,
inline code, quoted paragraphs and front matter. Keep table code intact
when splitting cells. Reject unsupported numeric ranges cleanly. Source: references/text.md.

## Acceptance Criteria

### A coding summary

Given a finished coding task, when the agent reports, then it states the
resulting behavior and only the checks it really ran. Source: SKILL.md.

### Saved output

Derive closed JSON keys and literal labels from the task. Check the saved
answer against them. Trace each item across retries and partial failures.
Reconcile per-run totals with persisted state and identify each cache owner.
