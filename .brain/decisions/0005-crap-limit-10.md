# 0005. Default CRAP limit of 10

Status: Active
Date: 2026-12-02
Supersedes: none
Applies to: skills/code-discipline/quality-thresholds.json, skills/code-discipline/scripts/gate_complexity.py
Source: commit 79f43cb

## Context

ub-mode keeps every function under CRAP 10. The bundled default was 30.

## Decision

1. The bundled default and the code fallback are both `crap_limit` 10.
2. This repository's own policy also uses 10.
3. A project that already saved a limit keeps it. New setups get 10.

## Rejected Alternatives

- **A limit of 30.** It let untested branching pass. At 10 the limit equals
  the cyclomatic limit, so a fully tested function at the complexity limit
  still passes, and any untested branching fails.
- **Rewriting saved project limits.** Policy belongs to the project; see
  [0007](0007-threshold-goals-from-defaults.md).

## Consequences

- One function here scored 10.14 and needed a new test.
- Raising the default again would let untested branches through.
