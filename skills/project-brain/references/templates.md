# Brain templates

Copy the template for the folder. Keep every heading and label, because the
check and the pointers depend on them.

## INDEX.md (one in each folder)

```markdown
# Decisions

- [0004 Optimistic UI for cart edits](0004-optimistic-ui.md) — why cart edits show before the server confirms
- [0002 One write queue](0002-one-write-queue.md) — Superseded by 0004
```

Write one line per file: a link and a one-line summary that helps an agent
choose. List every file in the folder, including inactive ones.

## decisions/NNNN-short-title.md

```markdown
# NNNN. Short title

Status: Active
Date: YYYY-MM-DD
Supersedes: none
Applies to: <paths or features>

## Context

The force behind the choice. Name the limit from outside the code.

## Decision

What was decided. Number the parts when there is more than one.

## Rejected Alternatives

- **Option.** Why it lost, and what would break if someone brought it back.

## Consequences

What is now easier, what is now harder, and what to watch.
```

To supersede it, edit only two lines: `Status: Superseded`, and a new line
`Superseded by: NNNN-new-title.md`.

## product/feature.md

For a single local source, put its repository path after `Source:` and its
verified SHA-256 after `Source SHA256:`. Omit the digest for people and tickets.
If the owner gives a review date, add `Review by: YYYY-MM-DD` below the source.

```markdown
# Feature name

Status: Active
Applies to: <paths>
Source: <ticket, specification, or person>

## Personas

Who uses this feature, and what they need from it.

## Invariants

### Invariant name

The rule, with numbers and units. Decision: <ADR link, if one exists>.

## Contracts

### System or field name

Direction: upstream | downstream. Schema: <path or URL>. Owner: <team>.
What each side guarantees, and what counts as a breaking change.

## Acceptance Criteria

### Criterion name

Given <state>, when <action>, then <result>.
```

Keep the terms in `product/glossary.md`, one heading per term, with
`Status: Active` at the top.

## experience/short-title.md

```markdown
# Short title

Status: Active
Applies to: <paths, tools, or commands>

**Trigger:** When <situation>.

**What Broke:** <failure mode>. <Why the intuitive fix failed.>

**Rule:** <The concrete guardrail to follow instead.>
```

Stay within 15 lines. If an entry needs more, the knowledge is a decision
or a product rule; write it there and link to it.
