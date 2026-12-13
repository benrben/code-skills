# 0006. Old installers hand off to the new installer

Status: Active
Date: 2026-11-11
Supersedes: none
Applies to: skills/code-discipline/scripts/install.py, tests/test_install.py
Source: commits 3f1efa0, 864a4ac, 2861058

## Context

Installed copies of `install.py` live on in many repositories. Each one
carries the rules of its own version. See the scar
[stale installer rules](../experience/stale-installer-rules.md).

## Decision

1. code-discipline is self-contained: one folder holds everything it needs.
2. `--update-current` downloads the skill. When the downloaded installer
   differs from the running one, the downloaded installer runs against the
   same target.
3. A deleted script keeps a comment-only placeholder at its old path, so a
   3.0.0 installer can download its old file list and hand off.

## Rejected Alternatives

- **Validating with the running installer's rules.** Copies from before a
  schema change rejected every update.
- **Deleting old files outright.** A 3.0.0 installer downloads a fixed file
  list, so it would fail before it could hand off.

## Consequences

- The placeholder files must stay; `LEGACY_PLACEHOLDERS` in tests/test_install.py pins them.
- An installer change must keep the handoff path working.
