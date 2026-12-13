# 0008. Fan out repair by file, and measure once

Status: Active
Date: 2026-09-01
Supersedes: none
Applies to: skills/code-discipline/SKILL.md, skills/code-discipline/scripts/quality_items.py
Source: commit 093592b, README.md

## Context

Large repair lists overwhelmed one agent. At a 300-turn cap, v3.4 delivered
0 of 2 green handoffs, and a 95-item report was fatal.

## Decision

1. For more than 12 items across more than 3 files, use at most four
   sub-agents. Each owns one production file and its tests.
2. The parent owns shared contracts, configuration, measurement, and commits.
3. Sub-agents never run `--init`, edit `.quality/`, or commit.
4. The parent reruns the fast gate once. That run is the evidence.

## Rejected Alternatives

- **One agent repairs everything.** The v3.4 result above.
- **Trusting a sub-agent's own green.** A sub-agent's green is a claim; only
  the parent's single rerun is evidence.

## Consequences

- v3.5 delivered 3 of 4 green handoffs in blind A/B rounds, and cleared the
  95-item report.
