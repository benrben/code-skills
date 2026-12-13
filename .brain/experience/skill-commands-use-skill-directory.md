# Skill commands use the skill directory

Status: Active
Applies to: skills/architecture-simplifier/SKILL.md, skills/agent-response/references/text.md

**Trigger:** When a SKILL.md or a reference tells the agent to run a bundled script.

**What Broke:** `python3 skills/architecture-simplifier/scripts/arch_analyze.py` worked only inside this checkout. From any other repository the path did not exist (commit 0c033c0).

**Rule:** Write `<skill-directory>/scripts/...`, and say that it is the folder that holds the SKILL.md.
