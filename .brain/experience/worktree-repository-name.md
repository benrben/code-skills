# Repository name inside a worktree

Status: Active
Applies to: skills/architecture-simplifier/scripts/arch_graph.py

**Trigger:** When code needs the repository's name and may run in a git worktree.

**What Broke:** The worktree folder name was reported as the project name (commit cd672f3, issue #11).

**Rule:** Resolve the name from `git rev-parse --git-common-dir`, not from the current folder.
