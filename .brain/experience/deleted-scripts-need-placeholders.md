# Deleted scripts need placeholders

Status: Active
Applies to: skills/code-discipline/scripts/, tests/test_install.py

**Trigger:** When you delete or rename a file in `skills/code-discipline/`.

**What Broke:** A 3.0.0 installer downloads a fixed file list before it hands off. A missing path stops it before the handoff (commit 2861058).

**Rule:** Leave a comment-only placeholder at each path a 3.0.0 installer downloads, and keep `LEGACY_PLACEHOLDERS` in tests/test_install.py in step.
