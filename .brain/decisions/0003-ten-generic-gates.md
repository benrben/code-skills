# 0003. Ten generic, zero-setup gates that judge the change

Status: Active
Date: 2026-11-11
Supersedes: none
Applies to: skills/code-discipline/scripts/
Source: commit 2861058

## Context

code-discipline had a 21-gate engine and a 10,000-line orchestrator. Many
gates needed project setup or a specific language.

## Decision

1. Ten language-agnostic gates run when an agent finishes work: shortcuts,
   secrets, file size, project checks, tests, coverage, complexity,
   duplication, dead code, and vulnerable dependencies. Comments became the
   eleventh in [0001](0001-comments-gate.md).
2. Judging is diff-scoped by default.
3. The orchestrator is split into small modules with a thin entry point.
4. A report shows issues only, with no hints or repair prompts.
5. Dead code counts production callers only.

## Rejected Alternatives

- **The 21-gate engine.** It held gherkin, smoke, mutation, flaky and slow
  tests, contracts, dependency health, hotspots, test integrity,
  extensibility, and a project profile. The commit names the goal, generic
  and zero-setup, but does not record why each gate lost.
- **Hints and repair prompts in reports.** Removed with no recorded reason.
- **Test calls counting as callers.** A function only tests call is dead in
  production. Commit 0cf6b06 then removed such functions from this repo.

## Consequences

- A project needs no setup for common languages.
- Deleted gate files stay as placeholders for old installers; see
  [0006](0006-installer-handoff.md).
- Thresholds moved to schema version 3.
