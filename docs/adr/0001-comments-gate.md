# 0001. The Comments gate: its scope and its limits

Status: accepted on 2 December 2026.

## Context

The code-discipline skill tells an agent to keep reasons out of comment
blocks. The agent writes the reason in a decision record and leaves one
comment line with the path. A written rule alone is easy to skip, so the rule
needed a check.

## Decision

1. The check is its own gate, the eleventh, with the key `comments`. It is
   not a part of the No shortcuts gate.
2. The gate matches text and needs no tools. A file extension selects the
   comment marker. Python files go through the standard tokenizer, so a `#`
   inside a string is not a comment.
3. The gate fails two things on added lines. The first is a block of more
   full-line comments than `comments.max_block_lines`. The second is a `Why:`
   or `Example:` pointer whose path does not exist.
4. The gate does not judge a shebang, a tool directive, a doc comment, or the
   header block before the first code line. In Go and Ruby a block directly
   above a declaration is documentation.
5. Whole-repository scope judges every comment block, like every other gate.
6. A project file that has no `comments` key gets the gate on, like every
   other gate.
7. This repository saves the gate as OFF. Its scripts had 79 old comment
   blocks when the gate was added.

## What was rejected and why

- **A new finding inside No shortcuts.** That gate must stay at zero findings
  and has no switch of its own. The comment rule is a style choice, so a
  project must be able to turn it off alone.
- **Pygments tokens.** They would add a tool the gate must wait for, and the
  gate would be BLOCKED without it. Pygments also does not mark doc comments
  the same way in every language, so the text rules would still be needed.
- **Review only in whole-repository scope.** A new project runs in that
  scope, and there the agent wrote every line. The rule would never be
  enforced where it matters most.

## Consequences

- Outside Python, a comment marker inside a multi-line string counts as a
  comment.
- In C, C++, and PHP the gate cannot tell plain `//` API documentation from a
  comment block.
- A project with old comment blocks runs the gate with `--local-changes`, or
  converts the blocks, or saves the gate as OFF.
- To turn the gate on here, convert the 79 old blocks first.
