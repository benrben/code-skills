# C prototypes are not callers

Status: Active
Applies to: skills/code-discipline/scripts/gate_dead_code_references.py

**Trigger:** When you change how the Dead code gate finds callers.

**What Broke:** A C, C++, or Objective-C header prototype counted as a call. A new function that was only declared and defined passed the gate (commit 0cf6b06).

**Rule:** A declaration in another file is never a caller. Test every caller rule with a declared-but-uncalled function.
