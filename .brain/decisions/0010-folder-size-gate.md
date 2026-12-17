# 0010. The Folder size gate counts, and the analyzer suggests groups

Status: Active
Date: 2026-12-18
Supersedes: none
Applies to: skills/code-discipline/scripts/gate_folder_size.py, skills/architecture-simplifier/scripts/arch_groups.py
Source: request by the project owner, 2026-12-18

## Context

The written rule "split a folder past about 10 source files" had no check.
Agents put new files where the old ones were. One project reached 127 files in
one folder, and 80 of its 176 folders held more than 10.

## Decision

1. Folder size is its own gate, the twelfth, with the key `folder_size`. It
   fails a folder over `folder_size.max_files`, 10 by default.
2. In change scope a folder fails only when the change adds files to it and
   it ends over the limit. A renamed folder is judged as the folder it was.
3. Files with a fixed place are not counted: tests, tooling files, package
   entry files, and migrations. A project lists other folders that must stay
   flat in `folder_size.flat`.
4. The gate only counts. `arch_groups.py` in architecture-simplifier suggests
   the sub-folders from imports, shared commits, shared users, and names. It
   never moves a file.
5. A project file that has no `folder_size` key gets the gate on, like every
   other gate.
6. This repository lists `skills/code-discipline/scripts` as flat, because
   installers download a fixed file list; see [0006](0006-installer-handoff.md).

## Rejected Alternatives

- **The gate in architecture-simplifier.** `install.py` installs
  code-discipline alone, so most projects would not have the gate.
- **Suggested groups in the gate report.** Reports show issues only; see
  [0003](0003-ten-generic-gates.md). The gate would also need an import reader
  for every language.
- **Moving files automatically.** With real folders hidden, 47% to 90% of the
  suggested pairs matched the folders people had chosen. That is good enough
  for a suggestion and not for a move.
- **Failing every full folder in change scope.** It would block a small fix in
  a project with old crowded folders.
- **A higher limit for one fixed folder.** It would loosen the rule for the
  whole project.

## Consequences

- Existing projects get the gate on with their next update. Of the last 150
  commits of the largest project, 24 would have failed, out of 34 that added
  source files.
- In Go a folder is a package, so a split changes the API. Such a project may
  need a higher limit.
- The gate counts files, not topics. Two unrelated topics in a small folder
  still pass.
