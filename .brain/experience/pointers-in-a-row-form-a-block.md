# Pointers in a row form a comment block

Status: Active
Applies to: skills/code-discipline/scripts/gate_comments.py, tests/test_gate_comments.py

**Trigger:** When you put two or more pointer comments on consecutive lines, in code or in a test fixture.

**What Broke:** The Comments gate counts consecutive full-line comments as one block. Four pointers in a row failed as "comment block of 4 lines" (this repository, 13 December 2026).

**Rule:** Write one pointer per place, with code between them.
