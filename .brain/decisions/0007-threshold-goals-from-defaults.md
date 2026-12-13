# 0007. Missing threshold goals come from the bundled defaults

Status: Active
Date: 2026-11-11
Supersedes: none
Applies to: skills/code-discipline/scripts/quality_config.py
Source: commits 09a8406, 2861058; `load_thresholds` in quality_config.py

## Context

When the skill gains a metric, a repository's own
`.quality/quality-thresholds.json` does not have it yet. The repository's
saved limits are its policy and must not change.

## Decision

1. A schema 3 file that lacks a goal gets the bundled default for it, in
   memory. Every value the repository set is kept.
2. A schema 2 file is migrated in memory: kept goals move to their schema 3
   sections, and every other goal comes from the bundled defaults.
3. Loading never writes the file.

## Rejected Alternatives

- **Migration code for each new goal.** Commit 09a8406 replaced it, because
  every new metric needed new code. A new goal now needs only a default.
- **Rewriting the repository's saved values.** Policy belongs to the
  project; see [0005](0005-crap-limit-10.md).

## Consequences

- Commit 09a8406 also wrote added goals back into the file before each run.
  The rewrite in 2861058 dropped that write-back and records no reason. So a
  repository's file can miss goals the gate still applies.
