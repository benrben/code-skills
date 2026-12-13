# Updates must restore the Claude link

Status: Active
Applies to: skills/code-discipline/scripts/install.py

**Trigger:** When you change how an install or an update writes files.

**What Broke:** An update refreshed `.agents/skills` but not the `.claude/skills` link, so Codex and Claude Code drifted apart. Updating one repository also left the others stale (commit 3a5cfde).

**Rule:** Every update, current or all, restores the sibling `.claude/skills` link. Use `--update-all` to refresh every recorded copy.
