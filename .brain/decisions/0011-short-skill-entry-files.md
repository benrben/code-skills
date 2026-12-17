# 0011. Skill entry files stay short, and each skill stands alone

Status: Active
Date: 2026-12-18
Supersedes: none
Applies to: skills/agent-response/SKILL.md, skills/architecture-simplifier/SKILL.md, skills/code-discipline/SKILL.md, skills/project-brain/SKILL.md, docs/release-check.md, tests/test_skill_package.py
Source: commits d5e1563, c4ca82f, 473a16c

## Context

Releases kept adding evidence blocks and sections for narrow cases to every
`SKILL.md`. Each use of a skill then paid for text that most tasks never
need. A user may install one skill alone, and the installer downloads a
fixed list of files (see [0006](0006-installer-handoff.md)). A review against
the skill-creator guide then found rules without reasons, repository habits
inside the skills and a broken link from one skill to another.

## Decision

1. `SKILL.md` holds what most tasks need. A narrow case lives in a
   `references/` file, and `SKILL.md` names that file with the trigger that
   sends the agent there. Moving a section deletes nothing.
2. No skill text depends on another skill. The release check that needs all
   four skills is a maintainer page, `docs/release-check.md`. Its script,
   `verify_handoff.py`, stays in code-discipline.
3. Each skill carries its own eval cases and trigger queries under
   `skills/<skill>/evals/`. The installer and the package leave them out.
4. A rule in a `SKILL.md` gives its reason.
5. `tests/test_skill_package.py` pins the line limit, the links that stay
   inside one skill, and the ban on joint-release wording.

## Rejected Alternatives

- **Keep the narrow sections in `SKILL.md`.** The four entry files were 6,948
  words and became 4,854 after the move. In paired agent evals the old and
  the new versions scored the same: 44 of 44 on Sonnet and 132 of 135 on
  Haiku. The extra text bought no accuracy.
- **Delete the narrow sections.** The cases they cover still happen, and an
  agent would lose the guidance.
- **Keep the joint release steps in a skill reference.** A user who installs
  one skill does not need them. The link between skills also broke.
- **Move `verify_handoff.py` out of code-discipline.** Installers download a
  fixed list of files, so it stays in the skill folder.

## Consequences

- A new narrow case goes into a reference file with a trigger, not into the
  entry file.
- Reasons cost words. The four entry files held 6,894 words at commit
  473a16c. Watch the line limit in the package test.
