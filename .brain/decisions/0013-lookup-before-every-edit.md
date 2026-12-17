# 0013. Agents run the brain lookup before every edit

Status: Active
Date: 2026-12-18
Supersedes: none
Applies to: skills/project-brain/, AGENTS.md
Source: commit 76a504b

## Context

Under [0002](0002-project-brain.md), point 4, an agent read only the targets
of `@brain:` pointers, or the indexes for new work. But an agent reaches the
code before the brain. A record can cover a file through its `Applies to:`
header alone, with no comment in the code. Such a record was never read
before the edit.

## Decision

1. Before an agent edits a file, it runs `brain_check.py --for-path` on every
   file it will change, in one call, and reads each record the lookup lists.
2. The lookup lists the `@brain:` pointers in each file, and every Active
   record in any of the three folders whose `Applies to:` covers the file.
3. Code reaches a record in two ways: an `Applies to:` header for a whole
   file or folder, and an `@brain:` comment on one surprising line.
4. This replaces point 4 of 0002 for existing code. The rest of 0002 stands:
   new work still starts from the three `INDEX.md` files, and no agent loads
   the whole brain.

## Rejected Alternatives

- **Read only pointer targets (0002, point 4).** A record can have an
  `Applies to:` header and no pointer. An agent that follows comments only
  never sees it.
- **Read the whole brain before an edit.** Most of it does not concern the
  task.

## Consequences

- The lookup is one more command before an edit. A project's agent
  instructions must name it, or agents never run it.
- The list may be incomplete. Each `note:` line of the lookup says where, so
  the agent acts on every note.
