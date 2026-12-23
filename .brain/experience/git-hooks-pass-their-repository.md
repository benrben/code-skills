# Git hooks pass their repository on

Status: Active
Applies to: skills/code-discipline/scripts/quality_commands.py, skills/code-discipline/scripts/quality_replay.py

**Trigger:** When code runs a project command in any folder, or `git` in another folder, and the program can start from a Git hook.

**What Broke:** Git gives a hook variables such as `GIT_DIR` and `GIT_INDEX_FILE`. The replay ran `git reset` in its own copy, but the variable pointed at the index of the real commit. The commit then lost its changes (fixed in 066366b). `git -C <folder>` does not help, because the variables win.

Project commands broke in the project's own folder too. A test that made a temporary repository wrote to the real one instead. The commit stopped, and the real repository was marked as bare (fixed in 3cc9366).

**Rule:** Drop `GIT_PLACE_VARIABLES` from the environment before any project command, and before any command that works in another folder. The gates' own Git calls in the checkout keep them, so they read the index of the commit in progress.
