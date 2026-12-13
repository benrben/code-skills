# 0002. The project brain: three folders, pointers, and a gated write-back

Status: Active
Date: 2026-12-13
Supersedes: none
Applies to: skills/project-brain/, skills/code-discipline/scripts/gate_comments.py

## Context

An agent is effective on a project when it knows the product truth, the
reasons behind the design, and what broke before. The skills kept only
decision records. Agents re-learned failures, guessed business rules, and
"improved" code back into patterns the team had rejected.

## Decision

1. A separate skill, `project-brain`, owns `.brain/`. It has three folders:
   `product/` (living truth), `decisions/` (append-only ADRs), and
   `experience/` (scars of at most 15 lines, merged and pruned).
2. Every file has `Status: Active`, `Superseded`, or `Deprecated`. Pointers
   must target Active files.
3. Code points with one line, `@brain: <path from .brain/>`, and only from
   code that looks strange for a recorded reason.
4. Agents read only pointer targets, or each folder's `INDEX.md` for new
   work. They never load the whole brain.
5. `product/` overrides the code, `decisions/` override agent preferences,
   and `experience/` is a hard guardrail. A direct conflict is a hard stop.
6. Every ADR has Rejected Alternatives, and only cross-cutting or
   regression-prone decisions get one.
7. Agents propose brain updates at the end of a task, only above a
   threshold, and write them after the user approves.
8. One script, `brain_check.py`, verifies the brain and every pointer. The
   Comments gate checks only that a pointer's path exists.

## Rejected Alternatives

- **Line numbers in pointers.** Any edit above the line makes them point to
  the wrong text, and no check can tell.
- **Automatic lesson writing.** The brain bloats with low-value entries, and
  wrong lessons become guardrails. The gated write-back replaced it.
- **Several pointer words (`Why:`, `Lesson:`, `Rule:`).** The folder already
  names the kind, so a second label adds nothing. `Why:` stays only for
  projects without a brain.
- **One root index.** It grows with every file and is read whole. A lean
  index per folder routes better.
- **Anchor and status checks inside the Comments gate.** They would copy the
  brain check's logic into a second place. The gate stays generic and cheap.
- **Folders under `docs/`.** One hidden folder keeps agent working knowledge
  apart from user-facing documentation.

## Consequences

- A project must run `brain_check.py` in its own checks or CI. Otherwise a
  superseded target or a renamed heading goes unnoticed.
- Approval adds a step at the end of a task, and an unanswered proposal is
  lost.
- `experience/` needs consolidation. The check warns past 30 entries.
