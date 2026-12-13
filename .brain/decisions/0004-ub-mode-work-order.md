# 0004. Adopt ub-mode's working method, in part

Status: Active
Date: 2026-12-02
Supersedes: none
Applies to: skills/code-discipline/SKILL.md
Source: commits 0943b69, 477472f

## Context

Agents using code-discipline had no stated order of work. They explained
code with long comment blocks that drifted from the code.

## Decision

1. The work order follows Robert C. Martin's ub-mode (MIT) in three stages:
   make it work, make it right, certify and hand off. Commit 477472f merged
   the rules into one order of thirteen steps.
2. ub-mode's architecture rules join the design rules: a domain model,
   checks at the boundary, idempotent operations, and one writer.
3. Comments point to a decision record instead of explaining code. See
   [0001](0001-comments-gate.md).
4. A commit message says why, what changed, and how it was proved.

## Rejected Alternatives

- **Pushing to main without being asked.** The skill pushes or rewrites
  history only when the user asks.
- **ub-mode's CRAP 10 limit, at first.** The default stayed 30 in this
  change. [0005](0005-crap-limit-10.md) adopted 10 later the same day.
- **ub-mode's separate crapper, dryer, and mutator tools.** The gates
  already measure CRAP and duplication. No other reason is recorded.

## Consequences

- The skill credits ub-mode, and its stages appear in the README.
